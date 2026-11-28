/*
 * Pressing the power button notifies PWRB. On this machine that only wakes
 * the panel. Pretending the lid closed does sleep, but macOS waits, then
 * keeps sleeping after wake because the lid still looks closed.
 *
 * This watches AppleACPIButton's ButtonEvents counter and, when the panel
 * was already on, runs `pmset displaysleepnow` (lock + panel off). A press
 * while the panel is off is left to the kernel, which wakes the panel.
 */
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static const int kPanelOn = 3;
static const useconds_t kPoll = 50000;
static const unsigned kIgnoreSeconds = 2;

static io_service_t service_in_plane(io_service_t svc, const char *cls) {
    if (svc) {
        if (IORegistryEntryInPlane(svc, kIOServicePlane))
            return svc;
        IOObjectRelease(svc);
    }
    return IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching(cls));
}

static int button_events(io_service_t svc) {
    CFTypeRef p = IORegistryEntryCreateCFProperty(svc, CFSTR("ButtonEvents"), kCFAllocatorDefault, 0);
    int n = -1;
    if (p && CFGetTypeID(p) == CFNumberGetTypeID())
        CFNumberGetValue(p, kCFNumberIntType, &n);
    if (p)
        CFRelease(p);
    return n;
}

static int panel_state(io_service_t svc) {
    CFDictionaryRef d = IORegistryEntryCreateCFProperty(svc, CFSTR("IOPowerManagement"), kCFAllocatorDefault, 0);
    int state = -1;
    if (d && CFGetTypeID(d) == CFDictionaryGetTypeID()) {
        CFTypeRef n = CFDictionaryGetValue(d, CFSTR("CurrentPowerState"));
        if (n && CFGetTypeID(n) == CFNumberGetTypeID())
            CFNumberGetValue((CFNumberRef)n, kCFNumberIntType, &state);
    }
    if (d)
        CFRelease(d);
    return state;
}

static void display_sleep_once(void) {
    pid_t pid = fork();
    if (pid < 0) {
        fprintf(stderr, "fork: %s\n", strerror(errno));
        return;
    }
    if (pid == 0) {
        execl("/usr/bin/pmset", "pmset", "displaysleepnow", (char *)NULL);
        _exit(127);
    }
    waitpid(pid, NULL, 0);
}

static void display_sleep(void) {
    /* The power-button event also counts as user activity and can turn the
     * panel back on. Sleep again after that tickle has been delivered. */
    display_sleep_once();
    usleep(300000);
    display_sleep_once();
    fprintf(stderr, "display sleep\n");
}

int main(int argc, char **argv) {
    int check = argc > 1 && strcmp(argv[1], "--check") == 0;
    io_service_t button = 0;
    io_service_t display = 0;
    int prev = -1;
    int have_prev = 0;
    int was_on = 0;
    time_t ignore_until = 0;

    setvbuf(stderr, NULL, _IOLBF, 0);
    for (;;) {
        int events;
        int state;
        int on;
        time_t now;

        button = service_in_plane(button, "AppleACPIButton");
        display = service_in_plane(display, "IODisplayWrangler");
        if (!button || !display) {
            fprintf(stderr, "waiting for button=%d display=%d\n", button != 0, display != 0);
            sleep(1);
            continue;
        }

        events = button_events(button);
        state = panel_state(display);
        on = state >= kPanelOn;
        now = time(NULL);

        if (check) {
            printf("events=%d panel=%d on=%d\n", events, state, on);
            IOObjectRelease(button);
            IOObjectRelease(display);
            return 0;
        }

        if (events >= 0) {
            int triggered = 0;
            if (!have_prev) {
                have_prev = 1;
                prev = events;
                triggered = events > 0;
            } else if (events != prev) {
                prev = events;
                triggered = 1;
            }
            if (triggered && was_on && on && now >= ignore_until) {
                ignore_until = now + kIgnoreSeconds;
                display_sleep();
                on = 0;
            }
        }

        was_on = on;
        usleep(kPoll);
    }
}
