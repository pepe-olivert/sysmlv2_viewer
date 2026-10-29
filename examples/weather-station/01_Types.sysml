package StationTypes {
    doc /* Items exchanged between the parts of the example weather station. */
    private import ScalarValues::Real;
    private import ScalarValues::String;

    item def ElectricalPower {
        attribute voltage_V : Real;
    }
    item def Measurement {
        attribute value : Real;
        attribute timestamp_s : Real;
    }
    item def DisplayFrame {
        attribute text : String;
    }
    item def StartCommand;
    item def StopCommand;
    item def FaultSignal;
}
