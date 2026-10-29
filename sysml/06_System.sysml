package StationSystem {
    doc /* One configured weather station and the requirements it is claimed to satisfy.
         * A 'satisfy' relationship is a design claim, not verification evidence. */
    private import StationStructure::*;
    private import StationRequirements::*;
    private import StationBehavior::*;

    part station : WeatherStation {
        attribute :>> mass_kg = 1.8;
        part power redefines power { attribute :>> capacity_Wh = 40.0; }
        part temperature redefines temperature {
            attribute :>> samplingPeriod_s = 10.0;
            attribute :>> minimum_C = -40.0;
            attribute :>> maximum_C = 60.0;
        }
        part humidity redefines humidity { attribute :>> samplingPeriod_s = 30.0; }
        part pressure redefines pressure { attribute :>> samplingPeriod_s = 60.0; }
        part enclosure redefines enclosure { attribute :>> protectionRating = "IP65"; }
        perform action cycle : MeasurementCycle;
        exhibit state modes : StationModes;
    }

    requirement measuredQuantities : MeasuredQuantities;
    requirement localDisplay : LocalDisplay;
    requirement massLimit : MassLimit;

    satisfy measuredQuantities by station;
    satisfy localDisplay by station;
    satisfy massLimit by station;
}
