/*
 * Prepare the I2C1 bus and the touchpad on it for VoodooI2C.
 *
 * DSDT: \_SB.PCI0.GPI0 is INT3450 only when GPHD != 1; otherwise _HID is
 * PNP0C02 and _STA is 0x03, so VoodooGPIO never attaches.
 * TPD0._CRS returns a GpioInt only when TPDM == 0, and TPD0._INI calls
 * SHPO only in that case. Both GNVS fields are set at table load so
 * GPI0._STA and TPD0._INI see the new values.
 *
 * SSCN/FMCN pass the firmware's I2C1 bus timings (GNVS SSx1/FMx1) to VoodooI2C.
 * Neither DSDT nor any OEM SSDT defines _INI, SSCN or FMCN under I2C1.
 */
DefinitionBlock ("", "SSDT", 2, "Y7000P", "TPD0", 0x00000000)
{
    External (_SB_.PCI0.I2C1, DeviceObj)
    External (GPHD, FieldUnitObj)
    External (TPDM, FieldUnitObj)
    External (SSH1, FieldUnitObj)
    External (SSL1, FieldUnitObj)
    External (SSD1, FieldUnitObj)
    External (FMH1, FieldUnitObj)
    External (FML1, FieldUnitObj)
    External (FMD1, FieldUnitObj)

    If (_OSI ("Darwin"))
    {
        GPHD = Zero
        TPDM = Zero
    }

    Scope (\_SB.PCI0.I2C1)
    {
        If (_OSI ("Darwin"))
        {
            Method (_INI, 0, NotSerialized)  // _INI: Initialize
            {
                TPDM = Zero
            }

            Method (SSCN, 0, Serialized)
            {
                Name (PKG, Package (0x03) { Zero, Zero, Zero })
                PKG [Zero] = SSH1
                PKG [One] = SSL1
                PKG [0x02] = SSD1
                Return (PKG)
            }

            Method (FMCN, 0, Serialized)
            {
                Name (PKG, Package (0x03) { Zero, Zero, Zero })
                PKG [Zero] = FMH1
                PKG [One] = FML1
                PKG [0x02] = FMD1
                Return (PKG)
            }
        }
    }
}
