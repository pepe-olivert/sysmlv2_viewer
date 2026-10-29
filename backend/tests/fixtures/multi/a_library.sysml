package Lib {
    doc /* Shared definitions used from another file. */
    part def Engine {
        port fuelIn : FuelPort;
        attribute power : Real;
    }
    port def FuelPort { in item fuel : Fuel; }
    item def Fuel;
    alias Motor for Engine;
}
