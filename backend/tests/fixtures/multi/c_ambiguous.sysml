package P1 { part def Dup; }
package P2 { part def Dup; }
package User {
    private import P1::*;
    private import P2::*;
    part d : Dup;
    part q : P1::Dup;
}
