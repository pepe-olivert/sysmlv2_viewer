package StationStructure {
    doc /* Logical architecture of a small automatic weather station. */
    private import ScalarValues::Real;
    private import ScalarValues::String;
    private import StationTypes::*;
    private import StationInterfaces::*;

    abstract part def Sensor {
        attribute samplingPeriod_s : Real;
        port supply : PowerInPort;
        port output : MeasurementOutPort;
    }
    part def TemperatureSensor :> Sensor {
        attribute minimum_C : Real;
        attribute maximum_C : Real;
    }
    part def HumiditySensor :> Sensor;
    part def PressureSensor :> Sensor;

    part def PowerSupply {
        attribute capacity_Wh : Real;
        port outlet : PowerOutPort;
    }
    part def Microcontroller;
    part def RealTimeClock;
    part def Controller {
        port supply : PowerInPort;
        port temperatureIn : MeasurementInPort;
        port humidityIn : MeasurementInPort;
        port pressureIn : MeasurementInPort;
        port displayOut : DisplayOutPort;
        part mcu : Microcontroller;
        part clock : RealTimeClock;
    }
    part def Display {
        port supply : PowerInPort;
        port frameIn : DisplayInPort;
    }
    part def Enclosure {
        attribute protectionRating : String;
    }

    part def WeatherStation {
        attribute mass_kg : Real;
        part power : PowerSupply;
        part controller : Controller;
        part temperature : TemperatureSensor;
        part humidity : HumiditySensor;
        part pressure : PressureSensor;
        part display : Display;
        part enclosure : Enclosure;

        connect power.outlet to controller.supply;
        connect power.outlet to temperature.supply;
        connect power.outlet to humidity.supply;
        connect power.outlet to pressure.supply;
        connect power.outlet to display.supply;
        interface temperatureLink : SensorLink connect temperature.output to controller.temperatureIn;
        interface humidityLink : SensorLink connect humidity.output to controller.humidityIn;
        connect pressure.output to controller.pressureIn;
        flow of Measurement from pressure.output.reading to controller.pressureIn.reading;
        connect controller.displayOut to display.frameIn;
    }
}
