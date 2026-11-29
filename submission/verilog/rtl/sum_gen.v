module sum_gen(
    output [3:0] sum,
    input [3:0] P,
    input [2:0] cout,
    input cin
);
    assign sum = P ^ {cout, cin};
endmodule

