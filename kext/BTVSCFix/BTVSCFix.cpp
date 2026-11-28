#include <Headers/kern_api.hpp>
#include <Headers/kern_patcher.hpp>
#include <Headers/kern_util.hpp>
#include <Headers/plugin_start.hpp>

#include <mach/memory_object_types.h>
#include <mach/vm_param.h>
#include <sys/param.h>
#include <sys/vnode.h>

/*
 * macOS 26.7.1 bluetoothd on a MacBookPro16,1 spoof claims an Intel
 * AX201 (USB 8087:0026) whose product name is "Bluetooth USB Host Controller".
 * That name is required for GetProductAndVendorID to obtain the ids.
 * Found_USB_Dongle then returns false, and HasInternalControllerAddr
 * stores chipset 1 (BCM_4350C2). The USB init step sends Broadcom VSC
 * Read Verbose Config Version Info only when the chipset is non-zero and
 * below 2000. Intel firmware does not answer (status 65535) and HCI init
 * aborts.
 *
 * Chipset 0 is THIRD_PARTY_DONGLE. The same init step skips the vendor
 * command when the chipset is 0, and the USB device is still claimed.
 * This replaces the one "mov edi, 1; call setChipset" on that fallback
 * with "xor edi, edi", so the stored chipset stays 0.
 *
 * The product-name string is not touched. The pattern includes the
 * following call displacement, so it matches only this site in the
 * 26.7.1 x86_64 bluetoothd.
 */

static const uint8_t kBcmFallbackFind[] = {
	0xBF, 0x01, 0x00, 0x00, 0x00, /* mov edi, 1 */
	0xE8, 0xFF, 0xEC, 0xF8, 0xFF, /* call setChipset */
	0xEB, 0x26                    /* jmp continue */
};

static const uint8_t kBcmFallbackRepl[] = {
	0x31, 0xFF, 0x90, 0x90, 0x90, /* xor edi, edi */
	0xE8, 0xFF, 0xEC, 0xF8, 0xFF,
	0xEB, 0x26
};

static mach_vm_address_t orig_cs_validate {};

static void patched_cs_validate_page(vnode_t vp, memory_object_t pager, memory_object_offset_t page_offset, const void *data, int *validated_p, int *tainted_p, int *nx_p) {
	FunctionCast(patched_cs_validate_page, orig_cs_validate)(vp, pager, page_offset, data, validated_p, tainted_p, nx_p);

	char path[PATH_MAX];
	int pathlen = PATH_MAX;
	if (vn_getpath(vp, path, &pathlen) != 0)
		return;
	if (strcmp(path, "/usr/sbin/bluetoothd") != 0)
		return;

	if (KernelPatcher::findAndReplace(const_cast<void *>(data), PAGE_SIZE, kBcmFallbackFind, kBcmFallbackRepl))
		SYSLOG("btvsc", "bluetoothd default chipset left at 0 (THIRD_PARTY_DONGLE); Broadcom VSC not sent");
}

static void pluginStart() {
	lilu.onPatcherLoadForce([](void *, KernelPatcher &patcher) {
		KernelPatcher::RouteRequest request {"_cs_validate_page", patched_cs_validate_page, orig_cs_validate};
		if (!patcher.routeMultipleLong(KernelPatcher::KernelID, &request, 1))
			SYSLOG("btvsc", "failed to route cs_validate_page");
	});
}

static const char *bootargOff[] {
	"-btvscoff"
};

static const char *bootargDebug[] {
	"-btvscdbg"
};

static const char *bootargBeta[] {
	"-btvscbeta"
};

PluginConfiguration ADDPR(config) {
	xStringify(PRODUCT_NAME),
	parseModuleVersion(xStringify(MODULE_VERSION)),
	LiluAPI::AllowNormal | LiluAPI::AllowInstallerRecovery | LiluAPI::AllowSafeMode,
	bootargOff,
	arrsize(bootargOff),
	bootargDebug,
	arrsize(bootargDebug),
	bootargBeta,
	arrsize(bootargBeta),
	KernelVersion::Monterey,
	KernelVersion::Tahoe,
	pluginStart
};
