/*
 * Stop GPE 0x6D from waking the system as soon as it sleeps.
 *
 * DSDT _PRW on GLAN, XDCI, HDAS and XHC calls GPRW(0x6D, ...). macOS then
 * treats those devices as wake sources, so a power-button sleep returns
 * immediately and the panel never stays off.
 *
 * The config patch renames only the DSDT method header GPRW (2 args) to XPRW.
 * Callers still invoke GPRW and land here. Under macOS, 0x6D is returned with
 * wake level 0. Every other GPE is forwarded to the original method.
 */
DefinitionBlock ("", "SSDT", 2, "Y7000P", "GPRW", 0x00000000)
{
    External (XPRW, MethodObj)

    Method (GPRW, 2, NotSerialized)
    {
        If (_OSI ("Darwin"))
        {
            If ((Arg0 == 0x6D))
            {
                Return (Package (0x02)
                {
                    0x6D,
                    Zero
                })
            }
        }

        Return (XPRW (Arg0, Arg1))
    }
}
