package ValidControl {
    // Control: expected to pass ANTLR syntax and official Pilot validation.
    private import ScalarValues::Real;
    item def Signal { attribute level : Real; }
    port def SignalOut { out item signal : Signal; }
    port def SignalIn { in item signal : Signal; }
    part def Source { port output : SignalOut; }
    part def Sink { attribute gain : Real; port input : SignalIn; }
    part def Chain {
        part source : Source;
        part sink : Sink;
        connect source.output to sink.input;
    }
    part chain : Chain {
        part sink redefines sink { attribute :>> gain = 2.0; }
    }
}
