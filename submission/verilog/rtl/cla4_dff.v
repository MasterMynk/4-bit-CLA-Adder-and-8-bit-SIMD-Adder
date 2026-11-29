module cla4_dff(
    output reg [3:0] sum,
    output reg cout,
    input [3:0] a, b,
    input cin, clk
);
    // int -- internal
    reg [3:0] a_int, b_int;
    reg cin_int;
    wire [3:0] sum_int;
    wire cout_int;

    cla4 adder(
        .sum(sum_int),
        .cout(cout_int),
        .a(a_int), .b(b_int),
        .cin(cin_int)
    );

    always @(posedge clk) begin
        a_int <= a;
        b_int <= b;
        cin_int <= cin;

        sum <= sum_int;
        cout <= cout_int;
    end
endmodule