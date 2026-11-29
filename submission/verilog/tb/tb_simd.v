`timescale 1ns / 1ps

module tb_simd;
    reg [7:0] a, b;
    reg cin, SIMD_MODE;
    wire [7:0] sum;
    wire cout0, cout1;
    reg [4:0] expected_low, expected_high;
    reg [7:0] expected_sum;
    integer modei, cini, ai, bi, checked_count;

    simd dut(
        .sum(sum),
        .cout0(cout0),
        .cout1(cout1),
        .a(a),
        .b(b),
        .cin(cin),
        .SIMD_MODE(SIMD_MODE)
    );

    initial begin
        $dumpfile("sim/simd.vcd");
        $dumpvars(0, tb_simd);
        checked_count = 0;

        // Both modes, both carry inputs, and all 256 x 256 operand pairs.
        for (modei = 0; modei <= 1; modei = modei + 1) begin
            SIMD_MODE = modei;
            for (cini = 0; cini <= 1; cini = cini + 1) begin
                cin = cini;
                for (ai = 0; ai <= 255; ai = ai + 1) begin
                    a = ai;
                    for (bi = 0; bi <= 255; bi = bi + 1) begin
                        b = bi;

                        // Five-bit arithmetic references retain each carry.
                        expected_low = {1'b0, a[3:0]} + {1'b0, b[3:0]} + cin;
                        expected_high = {1'b0, a[7:4]} + {1'b0, b[7:4]}
                                      + (SIMD_MODE ? 1'b0 : expected_low[4]);
                        expected_sum = {expected_high[3:0], expected_low[3:0]};
                        #10;

                        if (sum !== expected_sum || cout0 !== expected_low[4]
                            || cout1 !== expected_high[4]) begin
                            $display("FAIL: a=%b b=%b cin=%b SIMD_MODE=%b | expected sum=%b cout0=%b cout1=%b | got sum=%b cout0=%b cout1=%b",
                                     a, b, cin, SIMD_MODE, expected_sum,
                                     expected_low[4], expected_high[4], sum, cout0, cout1);
                            $finish;
                        end

                        checked_count = checked_count + 1;
                    end
                end
            end
        end

        $display("PASS: all %0d input combinations verified in both modes.", checked_count);
        $finish;
    end
endmodule
