/*
 * Enable the legacy RTC instead of the AWAC clock, which macOS does not support.
 *
 * DSDT: \_SB.AWAC is present when STAS == 0, \_SB.RTC when STAS == 1.
 * STAS is a field of the GNVS OperationRegion.
 * Neither DSDT nor any OEM SSDT defines \_SB._INI.
 */
DefinitionBlock ("", "SSDT", 2, "Y7000P", "AWAC", 0x00000000)
{
    External (STAS, FieldUnitObj)

    Scope (\_SB)
    {
        Method (_INI, 0, NotSerialized)  // _INI: Initialize
        {
            If (_OSI ("Darwin"))
            {
                STAS = One
            }
        }
    }
}
