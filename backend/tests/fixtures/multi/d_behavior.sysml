package Beh {
    action def Fly {
        first start;
        then action takeoff;
        then action cruise;
        action land;
        succession first cruise then land;
    }
    state def Modes {
        entry; then Off;
        state Off;
        accept StartSignal then On;
        state On;
        transition onToOff first On accept StopSignal then Off;
    }
    item def StartSignal;
    item def StopSignal;
}
