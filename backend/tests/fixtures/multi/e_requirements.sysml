package Reqs {
    private import Sys::*;
    requirement def <'R1'> MassReq {
        doc /* The vehicle mass shall be below 1500 kg. */
        subject v : Vehicle;
    }
    requirement massReq : MassReq;
    part v1 : Vehicle;
    satisfy massReq by v1;
    verification def MassTest {
        objective { verify massReq; }
    }
    dependency from v1 to massReq;
}
