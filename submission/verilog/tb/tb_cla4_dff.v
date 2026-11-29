`timescale 1ns / 1ps

module tb_cla4_dff;
    reg [3:0] a, b;
    reg cin;
    reg clk = 1;
    wire [3:0] sum;
    wire cout;
    integer i;
    integer expected_sum, prev_expected_sum;
    reg valid = 0;

    always #5 clk = ~clk;
    always #65 begin 
        $display("PASS: all 5 random input combinations verified.");
        $finish;
    end

    cla4_dff dut(
        .sum(sum),
        .cout(cout),
        .a(a), .b(b),
        .cin(cin),
        .clk(clk)
    );

    always @(negedge clk) begin
        a = $urandom_range(0, 15);
        b = $urandom_range(0, 15);
        cin = $urandom_range(0, 1);
        prev_expected_sum = expected_sum;
        expected_sum = a + b + cin;
    end

    always @(posedge clk) begin
        #1
        if (valid == 0) valid <= 1;
        else if (prev_expected_sum !== {cout, sum})
            $fatal(1, "Test failed for a=%d, b=%d, cin=%d. Expected sum=%d, got sum=%d", a, b, cin, prev_expected_sum, sum);
    end
endmodule
