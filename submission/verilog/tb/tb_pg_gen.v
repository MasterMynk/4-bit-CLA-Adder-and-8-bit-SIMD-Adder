`timescale 1ns / 1ps

module tb_pg_gen;
    reg [3:0] a, b;
    wire [3:0] P, G;
    integer ai, bi;

    reg [3:0] expected_P;
    reg [3:0] expected_G;

    pg_gen dut (
        .P(P),
        .G(G),
        .a(a),
        .b(b)
    );

    initial begin
        $dumpfile("sim/pg_gen.vcd");
        $dumpvars(0, tb_pg_gen);
        $monitor("time=%0t | a=%b b=%b | P=%b G=%b", $time, a, b, P, G);

        for (ai = 0; ai <= 15; ai = ai + 1) begin
            a = ai;
            for (bi = 0; bi <= 15; bi = bi + 1) begin
                b = bi;
                #5;
                
                expected_P = ai ^ bi;
                expected_G = ai & bi;

                if (expected_P !== P) begin
                    $display("FAIL: a=%h b=%h | P=%h expected=%h", ai, bi, P, expected_P);
                    $finish;
                end else if (expected_G !== G) begin
                    $display("FAIL: a=%h b=%h | G=%h expected=%h", ai, bi, G, expected_G);
                    $finish;
                end
            end
        end
        
        $display("PASS: all combinations verifiedd");
        $finish;
    end
endmodule
