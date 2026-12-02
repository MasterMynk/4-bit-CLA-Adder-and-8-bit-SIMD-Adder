* A and B launch on CLK. Cin goes straight to the CLA.
    XIn_a0 a0 clk a0_q vdd gnd DFF_C2MOS
    XIn_a1 a1 clk a1_q vdd gnd DFF_C2MOS
    XIn_a2 a2 clk a2_q vdd gnd DFF_C2MOS
    XIn_a3 a3 clk a3_q vdd gnd DFF_C2MOS
    XIn_b0 b0 clk b0_q vdd gnd DFF_C2MOS
    XIn_b1 b1 clk b1_q vdd gnd DFF_C2MOS
    XIn_b2 b2 clk b2_q vdd gnd DFF_C2MOS
    XIn_b3 b3 clk b3_q vdd gnd DFF_C2MOS
    XCore s0_d s1_d s2_d s3_d cout_d
        + a0_q a1_q a2_q a3_q b0_q b1_q b2_q b3_q cin vdd gnd REG_CORE
    XOut_s0 s0_d clk s0 vdd gnd DFF_C2MOS
    XOut_s1 s1_d clk s1 vdd gnd DFF_C2MOS
    XOut_s2 s2_d clk s2 vdd gnd DFF_C2MOS
    XOut_s3 s3_d clk s3 vdd gnd DFF_C2MOS
    XOut_cout cout_d clk cout vdd gnd DFF_C2MOS
