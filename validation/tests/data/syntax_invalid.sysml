package SyntaxInvalidControl {
    // Control: syntactically invalid (missing type after ':' and missing '}').
    private import ScalarValues::Real;
    part def Tank {
        attribute volume : ;
    }
    part def Plant {
        part tank : Tank;
}
