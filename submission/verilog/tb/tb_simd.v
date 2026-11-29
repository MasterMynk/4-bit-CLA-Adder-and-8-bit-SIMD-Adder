`timescale 1ns / 1ps

module tb_simd;
    reg [7:0] a, b;
    reg cin, SIMD_MODE;
    wire [7:0] sum;
    wire cout0, cout1;
    reg [4:0] expected_low, expected_high;
    reg [7:0] expected_sum;
    integer i, j, k, l, checked_count;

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
        for (i = 0; i < 2; i = i + 1) begin
            SIMD_MODE = i;
            for (j = 0; j < 2; j = j + 1) begin
                cin = j;
                for (k = 0; k < 2**8; k = k + 1) begin
                    a = k;
                    for (l = 0; l < 2**8; l = l + 1) begin
                        b = l;

                        // Five-bit arithmetic references retain each carry.
                        expected_low = {1'b0, a[3:0]} + {1'b0, b[3:0]} + cin;
                        expected_high = {1'b0, a[7:4]} + {1'b0, b[7:4]}
                                      + (SIMD_MODE ? 1'b0 : expected_low[4]);
                        expected_sum = {expected_high[3:0], expected_low[3:0]};
                        #10;

                        if (sum !== expected_sum || cout0 !== expected_low[4]
                            || cout1 !== expected_high[4])
                            $fatal(1, "FAIL: a=%b b=%b cin=%b SIMD_MODE=%b | expected sum=%b cout0=%b cout1=%b | got sum=%b cout0=%b cout1=%b",
                                   a, b, cin, SIMD_MODE, expected_sum,
                                   expected_low[4], expected_high[4], sum, cout0, cout1);

                        checked_count = checked_count + 1;
                    end
                end
            end
        end

        $display("PASS: all %0d input combinations verified in both modes.", checked_count);
        $finish;
    end
endmodule
