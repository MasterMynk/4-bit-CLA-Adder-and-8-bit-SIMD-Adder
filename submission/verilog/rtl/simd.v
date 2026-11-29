module simd(
    output [7:0] sum,
    output cout0, cout1,
    input [7:0] a, b,
    input cin, SIMD_MODE
);
    wire cin_int = ~SIMD_MODE & cout0;

    cla4 adder_lsb(
        .sum(sum[3:0]),
        .cout(cout0),
        .a(a[3:0]), .b(b[3:0]),
        .cin(cin)
    );

    cla4 adder_msb(
        .sum(sum[7:4]),
        .cout(cout1),
        .a(a[7:4]), .b(b[7:4]),
        .cin(cin_int)
    );
endmodule