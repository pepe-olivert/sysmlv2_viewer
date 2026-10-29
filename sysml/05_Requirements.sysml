package StationRequirements {
    doc /* Requirements of the example weather station. */
    private import StationStructure::*;

    requirement def <'WS-001'> MeasuredQuantities {
        doc /* The station shall measure air temperature, relative humidity and barometric pressure. */
        subject station : WeatherStation;
    }
    requirement def <'WS-002'> SamplingPeriod {
        doc /* Every sensor shall be sampled at least once every 60 s. */
        subject sensor : Sensor;
        require constraint { sensor.samplingPeriod_s <= 60.0 }
    }
    requirement def <'WS-003'> LocalDisplay {
        doc /* The station shall show the latest measurements on a local display. */
        subject station : WeatherStation;
    }
    requirement def <'WS-004'> MassLimit {
        doc /* The mass of the station shall not exceed 2.5 kg. */
        subject station : WeatherStation;
        require constraint { station.mass_kg <= 2.5 }
    }
}
