#include <mach/kmod.h>

extern kern_return_t BTVSCFix_kern_start(kmod_info_t *ki, void *data);
extern kern_return_t BTVSCFix_kern_stop(kmod_info_t *ki, void *data);

KMOD_EXPLICIT_DECL(BTVSCFix, "1.0.0", BTVSCFix_kern_start, BTVSCFix_kern_stop)
