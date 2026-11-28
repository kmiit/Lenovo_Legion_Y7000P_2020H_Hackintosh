DefinitionBlock ("", "SSDT", 2, "Y7K", "FNLED", 0x00000000)
{
    External (LSKD, IntObj)
    External (\_SB.SGOV, MethodObj)
    External (\_SB.PCI0.LPCB.EC0, DeviceObj)
    External (\_SB.PCI0.LPCB.EC0.XQDF, MethodObj)
    External (\_SB.PCI0.LPCB.EC0.ECAV, IntObj)
    External (\_SB.PCI0.LPCB.EC0.HKDB, IntObj)
    External (\_SB.PCI0.LPCB.EC0.LFCM, MutexObj)

    Scope (\_SB.PCI0.LPCB.EC0)
    {
        /* Esc Fn-lock lamp. Windows sets it from _WED when LSKD is 4.
         * macOS never evaluates _WED, so mirror HKDB onto the GPIO here. */
        Method (FLED, 0, NotSerialized)
        {
            If ((ECAV == Zero))
            {
                Return (Zero)
            }

            If ((Acquire (LFCM, 0xA000) == Zero))
            {
                If ((HKDB == One))
                {
                    \_SB.SGOV (0x03020016, One)
                }
                Else
                {
                    \_SB.SGOV (0x03020016, Zero)
                }

                Release (LFCM)
            }

            Return (Zero)
        }

        Method (_QDF, 0, NotSerialized)
        {
            XQDF ()
            If ((LSKD == 0x04))
            {
                FLED ()
            }
        }
    }

    Scope (\_SB)
    {
        Device (FNLD)
        {
            Name (_HID, "Y7KF0001")
            Method (_INI, 0, NotSerialized)
            {
                \_SB.PCI0.LPCB.EC0.FLED ()
            }
        }
    }
}
