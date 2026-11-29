module pg_gen(
    output [3:0] P, G,
    input [3:0] a, b
);
    assign P = a ^ b;
    assign G = a & b;
endmodule
