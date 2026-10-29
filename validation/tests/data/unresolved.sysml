package UnresolvedControl {
    // Control: syntactically valid, but 'Pump' is not defined anywhere (a name-resolution error).
    part def Plant {
        part pump : Pump;
    }
}
