/*
 * Power off and hide the NVIDIA RTX 2060 under macOS.
 *
 * OEM _OFF (ssdt13) calls PGOF, which is a no-op when SGGP == 0 or when
 * GGOV(0x03060000) already reads 0. On this MUXless Legion the firmware
 * often leaves the card powered, so also drop the same GPIOs GPPR uses:
 *   0x03060004 = reset, 0x03060000 = power rail.
 *
 * PEGP has no OEM _STA; returning 0 hides the device from IOPCIFamily
 * so it cannot be powered back on. Disable this table when using
 * nvidia-macos-driver.
 */
DefinitionBlock ("", "SSDT", 2, "Y7000P", "dGPUOff", 0x00002000)
{
    External (_SB_.PCI0.PEG0.PEGP, DeviceObj)
    External (_SB_.PCI0.PEG0.PEGP._OFF, MethodObj)
    External (_SB_.SGOV, MethodObj)

    Scope (\_SB.PCI0.PEG0.PEGP)
    {
        Method (_STA, 0, NotSerialized)  // _STA: Status
        {
            If (_OSI ("Darwin"))
            {
                Return (Zero)
            }

            Return (0x0F)
        }
    }

    Scope (\_SB)
    {
        Device (DGOF)
        {
            Name (_HID, "DGOF0000")  // _HID: Hardware ID
            Method (_STA, 0, NotSerialized)  // _STA: Status
            {
                If (_OSI ("Darwin"))
                {
                    Return (0x0F)
                }
                Else
                {
                    Return (Zero)
                }
            }

            Method (_INI, 0, NotSerialized)  // _INI: Initialize
            {
                If (_OSI ("Darwin"))
                {
                    If (CondRefOf (\_SB.PCI0.PEG0.PEGP._OFF))
                    {
                        \_SB.PCI0.PEG0.PEGP._OFF ()
                    }

                    If (CondRefOf (\_SB.SGOV))
                    {
                        \_SB.SGOV (0x03060004, Zero)
                        Sleep (0x02)
                        \_SB.SGOV (0x03060000, Zero)
                    }
                }
            }
        }
    }
}
