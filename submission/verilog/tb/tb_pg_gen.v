`timescale 1ns / 1ps

module tb_pg_gen;
    reg [3:0] a, b;
    wire [3:0] P, G;
    integer i;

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

        // Exercise five randomly generated operand combinations.
        for (i = 0; i < 5; i = i + 1) begin
            a = $urandom_range(0, 15);
            b = $urandom_range(0, 15);
            #10;

            if (P !== (a ^ b) || G !== (a & b)) begin
                $fatal(1, "FAIL: a=%b b=%b | P=%b G=%b | expected P=%b G=%b",
                       a, b, P, G, (a ^ b), (a & b));
            end
        end

        $display("PASS: all 5 random input combinations verified.");
        $finish;
    end
endmodule
