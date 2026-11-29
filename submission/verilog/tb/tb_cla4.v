`timescale 1ns / 1ps

module tb_cla4;
    reg [3:0] a, b;
    reg cin;

    wire [3:0] sum;
    wire cout;
    reg [3:0] expected_sum;
    reg expected_cout;

    cla4 dut(
        .sum(sum),
        .cout(cout),
        .a(a),
        .b(b),
        .cin(cin)
    );

    initial begin
        $dumpfile("sim/cla4.vcd");
        $dumpvars(0, tb_cla4);
        $monitor("time=%0t | a=%d b=%d cin=%d | sum=%d cout=%d", $time, a, b, cin, sum, cout);

        // for loop doing 5 iterations of random input combinations
        for (int i = 0; i < 5; i++) begin
            a = $urandom_range(0, 15);
            b = $urandom_range(0, 15);
            cin = $urandom_range(0, 1);
            #10;

            {expected_cout, expected_sum} = a + b + cin;

            if (sum !== expected_sum || cout !== expected_cout) begin
                $fatal(1, "FAIL: a=%b b=%b cin=%b | sum=%b cout=%b | expected sum=%b cout=%b",
                       a, b, cin, sum, cout, expected_sum, expected_cout);
            end
        end

        $display("PASS: all 5 random input combinations verified.");
        $finish;
    end
endmodule