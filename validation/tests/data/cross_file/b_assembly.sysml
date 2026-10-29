package Assembly {
    // Uses definitions of another file: resolves only when both files are validated together.
    private import Definitions::*;
    part def Skid {
        part pump : Pump;
        part valve : Valve;
    }
    part skid : Skid {
        part pump redefines pump { attribute :>> flowRate = 12.5; }
    }
}
