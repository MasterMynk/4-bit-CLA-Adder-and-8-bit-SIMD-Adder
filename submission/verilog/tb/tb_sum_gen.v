`timescale 1ns / 1ps

module tb_sum_gen;
    reg [3:0] P;
    reg [2:0] cout;
    reg cin;
    wire [3:0] sum;
    reg [3:0] expected_sum;
    integer pi, couti, cini;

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

        // Exercise all 16 x 8 x 2 combinations of P, cout, and cin.
        for (pi = 0; pi <= 15; pi = pi + 1) begin
            P = pi;
            for (couti = 0; couti <= 7; couti = couti + 1) begin
                cout = couti;
                for (cini = 0; cini <= 1; cini = cini + 1) begin
                    cin = cini;
                    expected_sum = P ^ {cout, cin};
                    #5;

                    if (sum !== expected_sum) begin
                        $display("FAIL: P=%b cout=%b cin=%b | sum=%b | expected sum=%b",
                                 P, cout, cin, sum, expected_sum);
                        $finish;
                    end
                end
            end
        end

        $display("PASS: all 256 input combinations verified.");
        $finish;
    end
endmodule
