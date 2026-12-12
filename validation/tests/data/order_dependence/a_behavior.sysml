package OrderBehavior {
    private import OrderStructure::*;
    item def Cmd;
    part def Controller :> Base {
        state def Modes {
            state idle { entry action notify { send new Cmd() via cmdPort; } }
            transition first start then idle;
        }
        exhibit state modes : Modes;
    }
}
