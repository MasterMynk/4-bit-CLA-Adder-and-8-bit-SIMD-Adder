`timescale 1ns / 1ps

module tb_sum_gen;
    reg [3:0] P;
    reg [2:0] cout;
    reg cin;
    wire [3:0] sum;
    reg [3:0] expected_sum;
    integer i;

    sum_gen dut (
        .sum(sum),
        .P(P),
        .cout(cout),
        .cin(cin)
    );

    initial begin
        $dumpfile("sim/sum_gen.vcd");
        $dumpvars(0, tb_sum_gen);
        $monitor("time=%0t | P=%b cout=%b cin=%b | sum=%b",
                 $time, P, cout, cin, sum);

        // Exercise five randomly generated input combinations.
        for (i = 0; i < 5; i = i + 1) begin
            P = $urandom_range(0, 15);
            cout = $urandom_range(0, 7);
            cin = $urandom_range(0, 1);

            expected_sum = P ^ {cout, cin};
            #10;

            if (sum !== expected_sum) begin
                $fatal(1, "FAIL: P=%b cout=%b cin=%b | sum=%b | expected sum=%b",
                       P, cout, cin, sum, expected_sum);
            end
        end

        $display("PASS: all 5 random input combinations verified.");
        $finish;
    end
endmodule
