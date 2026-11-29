module cla4(
    output [3:0] sum,
    output cout,
    input [3:0] a, b,
    input cin
);
    wire [3:0] P, G;
    wire [3:0] carry;

    pg_gen pg_inst(
        .P(P),
        .G(G),
        .a(a),
        .b(b)
    );

    carry_gen carry_inst(
        .cout(carry),
        .P(P),
        .G(G),
        .cin(cin)
    );

    sum_gen sum_inst(
        .sum(sum),
        .P(P),
        .cout(carry[2:0]),
        .cin(cin)
    );

    assign cout = carry[3];
endmodule
