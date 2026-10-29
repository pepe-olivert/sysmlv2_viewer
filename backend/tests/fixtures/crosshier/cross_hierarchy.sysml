// Regression fixture (stabilization S1): edges that cross the diagram hierarchy and imports owned by namespaces
// other than packages. Each construct reproduces a pattern of the official SysML v2 examples that crashed the
// layout or lost an import edge.
package CrossHierarchy {
    package Definitions {
        port def FuelPort { out item fuel; }
        part def Tank { port fuelOut : FuelPort; }
        part def Pump { port pumpIn : ~FuelPort; port pumpOut : FuelPort; }
        part def Camera {
            // import owned by a part definition, not by a package
            private import Behavior::*;
            perform takePicture;
        }
    }
    package Aliases {
        alias Cam for Definitions::Camera;
    }
    package Behavior {
        action takePicture {
            first start;
            then action focus;
            then action shoot;
            then done;
        }
        state def VehicleStates {
            state operational {
                // initial succession inside a nested state
                first start then off;
                state off;
                state on;
                transition offToOn first off then on;
            }
        }
    }
    package Structure {
        public import Definitions::*;
        // membership import of an alias
        private import Aliases::Cam;
        part camera : Cam;
        part vehicle {
            port fuelTankPort : FuelPort;
            part tank : Tank;
            part pump : Pump;
            // binding from the context's boundary port to a nested part's port
            bind fuelTankPort = pump.pumpOut;
            connect tank.fuelOut to pump.pumpIn;
        }
    }
    package Nested {
        package Inner { part def X; }
        // import from a package of its own nested package
        private import Inner::*;
        part x : X;
    }
    // dependency from a package to its own nested package
    dependency from Nested to Nested::Inner;
}
