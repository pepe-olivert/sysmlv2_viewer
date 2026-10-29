package SemanticInvalidControl {
    // Control: syntactically valid and fully name-resolvable, but violates SysML v2 typing constraints checked by
    // the Pilot SysMLValidator:
    //   - a port usage must be typed by port definitions      (validatePortUsageType)
    //   - a part usage must be typed by item/part definitions  (validateOccurrenceUsageType)
    private import ScalarValues::Real;
    attribute def Volume :> Real;
    port def FluidPort;
    part def Tank { attribute volume : Volume; }
    part def Plant {
        port inlet : Tank;
        part tank : Volume;
    }
}
