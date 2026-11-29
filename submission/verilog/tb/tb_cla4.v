`timescale 1ns / 1ps

module tb_cla4;
    reg [3:0] a, b;
    reg cin;

    wire [3:0] sum;
    wire cout;
    reg [3:0] expected_sum;
    reg expected_cout;

    integer ai, bi, cini;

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

        for (ai = 0; ai <= 15; ai = ai + 1) begin
            a = ai;
            for (bi = 0; bi <= 15; bi = bi + 1) begin
                b = bi;
                for (cini = 0; cini <= 1; cini = cini + 1) begin
                    cin = cini;
                    #5;
                    {expected_cout, expected_sum} = ai + bi + cini;
                    if (sum !== expected_sum) begin
                        $display("FAIL: a=%h b=%h cin=%h | sum=%h | expected_sum=%h", ai, bi, cini, sum, expected_sum);
                        $finish;
                    end else if (cout !== expected_cout) begin
                        $display("FAIL: a=%h b=%h cin=%h | cout=%h | expected_cout=%h", ai, bi, cini, cout, expected_cout);
                        $finish;
                    end
                end
            end
        end
        $display("PASS: all combinations verified for cla4.v");
        $finish;
    end
endmodule