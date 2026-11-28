/*
 * XCPM power management: load X86PlatformPlugin for the CPU.
 *
 * CPUs are legacy Processor objects \_SB.PR00 - \_SB.PR19 (DSDT).
 * No OEM table defines _DSM on PR00, so it can be added here.
 */
DefinitionBlock ("", "SSDT", 2, "Y7000P", "CpuPlug", 0x00003000)
{
    External (_SB_.PR00, ProcessorObj)

    Scope (\_SB.PR00)
    {
        If (_OSI ("Darwin"))
        {
            Method (_DSM, 4, NotSerialized)  // _DSM: Device-Specific Method
            {
                If ((Arg2 == Zero))
                {
                    Return (Buffer (One)
                    {
                         0x03                                             // .
                    })
                }

                Return (Package (0x02)
                {
                    "plugin-type",
                    One
                })
            }
        }
    }
}
