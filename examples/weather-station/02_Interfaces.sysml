package StationInterfaces {
    doc /* Ports and interfaces of the example weather station. */
    private import StationTypes::*;

    port def PowerOutPort { out item power : ElectricalPower; }
    port def PowerInPort { in item power : ElectricalPower; }
    port def MeasurementOutPort { out item reading : Measurement; }
    port def MeasurementInPort { in item reading : Measurement; }
    port def DisplayOutPort { out item content : DisplayFrame; }
    port def DisplayInPort { in item content : DisplayFrame; }

    interface def SensorLink {
        doc /* Connects a sensor output to a controller input. */
        end supplier : MeasurementOutPort;
        end consumer : MeasurementInPort;
    }
}
