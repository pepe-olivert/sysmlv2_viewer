package StationBehavior {
    doc /* Measurement cycle and operating modes of the weather station. */
    private import StationTypes::*;

    action def AcquireMeasurements;
    action def UpdateDisplay;

    action def MeasurementCycle {
        action wakeUp;
        then action acquire : AcquireMeasurements;
        then action publish : UpdateDisplay;
        then action sleep;
    }

    state def StationModes {
        entry; then Off;
        state Off;
        state Measuring;
        state Fault;
        transition powerOn first Off accept StartCommand then Measuring;
        transition powerOff first Measuring accept StopCommand then Off;
        transition failure first Measuring accept FaultSignal then Fault;
        transition reset first Fault accept StartCommand then Off;
    }
}
