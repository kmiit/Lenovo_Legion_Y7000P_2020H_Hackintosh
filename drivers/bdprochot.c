/*
 * Clear IA32_POWER_CTL bit 0 (bidirectional PROCHOT) on every logical CPU.
 *
 * i7-10750H then stops sitting at 800 MHz when the EC holds PROCHOT# because
 * of the dGPU. Package thermal throttle inside the CPU is unchanged.
 * Runs once from OpenCore, before macOS starts.
 */

typedef unsigned char UINT8;
typedef unsigned short UINT16;
typedef unsigned short CHAR16;
typedef unsigned int UINT32;
typedef unsigned long long UINT64;
typedef unsigned long long UINTN;
typedef UINT64 EFI_STATUS;
typedef void *EFI_HANDLE;
typedef UINT8 BOOLEAN;

#define EFI_SUCCESS 0
#define EFI_ERROR_BIT 0x8000000000000000ULL

typedef struct {
    UINT64 Signature;
    UINT32 Revision;
    UINT32 HeaderSize;
    UINT32 Crc32;
    UINT32 Reserved;
} EFI_TABLE_HEADER;

struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL;

typedef EFI_STATUS (*EFI_TEXT_STRING)(struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, CHAR16 *String);

typedef struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL {
    void *Reset;
    EFI_TEXT_STRING OutputString;
} EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL;

typedef struct {
    EFI_TABLE_HEADER Hdr;
    void *RaiseTPL;
    void *RestoreTPL;
    void *AllocatePages;
    void *FreePages;
    void *GetMemoryMap;
    void *AllocatePool;
    void *FreePool;
    void *CreateEvent;
    void *SetTimer;
    void *WaitForEvent;
    void *SignalEvent;
    void *CloseEvent;
    void *CheckEvent;
    void *InstallProtocolInterface;
    void *ReinstallProtocolInterface;
    void *UninstallProtocolInterface;
    void *HandleProtocol;
    void *Reserved;
    void *RegisterProtocolNotify;
    void *LocateHandle;
    void *LocateDevicePath;
    void *InstallConfigurationTable;
    void *LoadImage;
    void *StartImage;
    void *Exit;
    void *UnloadImage;
    void *ExitBootServices;
    void *GetNextMonotonicCount;
    void *Stall;
    void *SetWatchdogTimer;
    void *ConnectController;
    void *DisconnectController;
    void *OpenProtocol;
    void *CloseProtocol;
    void *OpenProtocolInformation;
    void *ProtocolsPerHandle;
    void *LocateHandleBuffer;
    EFI_STATUS (*LocateProtocol)(void *Protocol, void *Registration, void **Interface);
} EFI_BOOT_SERVICES;

typedef struct {
    EFI_TABLE_HEADER Hdr;
    CHAR16 *FirmwareVendor;
    UINT32 FirmwareRevision;
    UINT32 Reserved;
    EFI_HANDLE ConsoleInHandle;
    void *ConIn;
    EFI_HANDLE ConsoleOutHandle;
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *ConOut;
    EFI_HANDLE StandardErrorHandle;
    void *StdErr;
    void *RuntimeServices;
    EFI_BOOT_SERVICES *BootServices;
} EFI_SYSTEM_TABLE;

typedef struct {
    UINT32 Data1;
    UINT16 Data2;
    UINT16 Data3;
    UINT8 Data4[8];
} EFI_GUID;

typedef void (*EFI_AP_PROCEDURE)(void *Buffer);

typedef struct {
    void *GetNumberOfProcessors;
    void *GetProcessorInfo;
    EFI_STATUS (*StartupAllAPs)(void *This, EFI_AP_PROCEDURE Procedure, BOOLEAN SingleThread,
                                void *WaitEvent, UINTN TimeoutInMicroSeconds,
                                void *ProcedureArgument, UINTN **FailedCpuList);
} EFI_MP_SERVICES_PROTOCOL;

#define MSR_IA32_POWER_CTL 0x1FC

static UINT64 rdmsr(UINT32 msr) {
    UINT32 lo, hi;
    __asm__ volatile("rdmsr" : "=a"(lo), "=d"(hi) : "c"(msr));
    return ((UINT64)hi << 32) | lo;
}

static void wrmsr(UINT32 msr, UINT64 value) {
    UINT32 lo = (UINT32)value;
    UINT32 hi = (UINT32)(value >> 32);
    __asm__ volatile("wrmsr" : : "c"(msr), "a"(lo), "d"(hi));
}

static void clear_bd_prochot(void *unused) {
    (void)unused;
    wrmsr(MSR_IA32_POWER_CTL, rdmsr(MSR_IA32_POWER_CTL) & ~1ULL);
}

static const EFI_GUID kMpServicesGuid = {
    0x3fdda605, 0xa76e, 0x4f46, {0xad, 0x29, 0x12, 0xf4, 0x53, 0x1b, 0x3d, 0x08}
};

EFI_STATUS efi_main(EFI_HANDLE image, EFI_SYSTEM_TABLE *st) {
    (void)image;
    UINT64 before = rdmsr(MSR_IA32_POWER_CTL);
    EFI_MP_SERVICES_PROTOCOL *mp = 0;
    EFI_STATUS status = st->BootServices->LocateProtocol((void *)&kMpServicesGuid, 0, (void **)&mp);
    if ((status & EFI_ERROR_BIT) == 0 && mp != 0)
        mp->StartupAllAPs(mp, clear_bd_prochot, 0, 0, 100000, 0, 0);
    clear_bd_prochot(0);

    UINT64 after = rdmsr(MSR_IA32_POWER_CTL);
    const CHAR16 *msg = (before & 1) ? u"BD PROCHOT: cleared\r\n" : u"BD PROCHOT: already off\r\n";
    if ((after & 1) != 0)
        msg = u"BD PROCHOT: clear failed\r\n";
    st->ConOut->OutputString(st->ConOut, (CHAR16 *)msg);
    return EFI_SUCCESS;
}
