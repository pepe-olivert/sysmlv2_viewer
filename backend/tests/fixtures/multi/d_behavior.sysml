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
    view flyView {
        expose Fly::*;
        render Views::asInterconnectionDiagram;
        filter @SysML::ActionUsage;
    }
    view modesView {
        expose Modes::**;
        filter @SysML::StateUsage;
    }
    item def StartSignal;
    item def StopSignal;
}
