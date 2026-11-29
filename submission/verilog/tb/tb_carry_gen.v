`timescale 1ns / 1ps

module tb_carry_gen;
    reg [3:0] P, G;
    reg cin;
    wire [3:0] cout;
    reg [4:0] expected_carry;
    integer i, j, k, bit_index;

    carry_gen dut (
        .cout(cout),
        .P(P),
        .G(G),
        .cin(cin)
    );

    initial begin
        $dumpfile("sim/carry_gen.vcd");
        $dumpvars(0, tb_carry_gen);
        $monitor("time=%0t | P=%b G=%b cin=%b | cout=%b",
                 $time, P, G, cin, cout);

        // Exercise all 16 x 16 x 2 combinations of P, G, and cin.
        for (i = 0; i < 16; i = i + 1) begin
            for (j = 0; j < 16; j = j + 1) begin
                for (k = 0; k < 2; k = k + 1) begin
                    P = i;
                    G = j;
                    cin = k;

                    // Independent reference using the carry recurrence.
                    expected_carry[0] = cin;
                    for (bit_index = 0; bit_index < 4; bit_index = bit_index + 1) begin
                        expected_carry[bit_index + 1] = G[bit_index]
                            | (P[bit_index] & expected_carry[bit_index]);
                    end
                    #10;

                    // cout[0:3] represent C1 through C4.
                    if (cout !== expected_carry[4:1]) begin
                        $display("FAIL: P=%b G=%b cin=%b | cout=%b | expected cout=%b",
                               P, G, cin, cout, expected_carry[4:1]);
                        $finish;
                    end
                end
            end
        end

        $display("PASS: all 512 input combinations verified.");
        $finish;
    end
endmodule
