package Sys {
    public import Lib::*;
    part def Vehicle {
        part engine : Engine [1];
        part tank : Tank;
        part wheels : Wheel [4];
        connect tank.fuelOut to engine.fuelIn;
        flow of Fuel from tank.fuelOut to engine.fuelIn;
        interface tank.fuelOut to engine.fuelIn;
    }
    part def Tank { port fuelOut : ~FuelPort; }
    part def Wheel;
    part car : Vehicle {
        part engine redefines engine;
        part m : Motor;
    }
    part def Broken {
        part x : DoesNotExist;
        part y : Lib::Nope;
        connect engine.fuelIn to y.whatever;
    }
}
