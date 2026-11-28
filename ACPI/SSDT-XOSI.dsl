/*
 * Make the DSDT believe it runs on Windows when booted by macOS.
 *
 * Requires the config.plist ACPI patch _OSI -> XOSI
 * (Find 5F4F5349, Replace 584F5349) limited to TableSignature DSDT,
 * so the real _OSI calls in this and other added tables are untouched.
 *
 * Without it OSYS stays 0x03E8 and \_SB.PCI0.I2C1.TPD0 falls back to an
 * APIC interrupt the touchpad driver cannot use.
 *
 * The list must contain every Windows string the DSDT checks
 * (currently up to "Windows 2015").
 */
DefinitionBlock ("", "SSDT", 2, "Y7000P", "XOSI", 0x00001000)
{
    Method (XOSI, 1, NotSerialized)
    {
        If (_OSI ("Darwin"))
        {
            Local0 = Package ()
                {
                    "Windows 2001",
                    "Windows 2001 SP1",
                    "Windows 2001 SP2",
                    "Windows 2001.1",
                    "Windows 2006",
                    "Windows 2009",
                    "Windows 2012",
                    "Windows 2013",
                    "Windows 2015"
                }
            Return ((Ones != Match (Local0, MEQ, Arg0, MTR, Zero, Zero)))
        }

        Return (_OSI (Arg0))
    }
}
