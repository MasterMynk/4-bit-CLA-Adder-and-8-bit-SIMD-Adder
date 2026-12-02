`timescale 1ns / 1ps

module tb_cla4_dff;
    reg [3:0] a=0, b=0;
    reg cin=0;
    reg clk = 0;
    wire [3:0] sum;
    wire cout;

    reg [3:0] curr_sum=0, prev_sum;
    reg curr_cout=0, prev_cout;
    integer count = 0;
    reg valid = 0;

    always #5 clk = ~clk;
    cla4_dff dut(
        .sum(sum),
        .cout(cout),
        .a(a), .b(b),
        .cin(cin),
        .clk(clk)
    );

    always @(negedge clk) begin
        {a, b, cin} = {a, b, cin} + 1;
        {prev_cout, prev_sum} = {curr_cout, curr_sum};
        {curr_cout, curr_sum} = a + b + cin;
    end

    always @(posedge clk) begin
        #1;
        if (!valid) valid = 1;
        else begin
            if (sum !== prev_sum) begin
                $display("FAIL: a=%h b=%h cin=%h | sum=%h | expected sum=%h", a, b, cin, sum, prev_sum);
                $finish;
            end else if (cout !== prev_cout) begin
                $display("FAIL: a=%h b=%h cin=%h | cout=%h | expected cout=%h", a, b, cin, cout, prev_cout);
                $finish;
            end

            count = count + 1;
            if (count == 512) begin
                $display("PASS: All %d tests passed successfully!", count);
                $finish;
            end
        end
    end

    initial begin
        $dumpfile("sim/cla4_dff.vcd");
        $dumpvars(0, tb_cla4_dff);
        $monitor("time=%0t | clk=%b | a=%d b=%d cin=%d | sum=%d cout=%d", $time, clk, a, b, cin, sum, cout);
    end
endmodule
