`timescale 1ns / 1ps

module tb_cla4_dff;
    reg [3:0] a, b;
    reg cin, clk;
    wire [3:0] sum;
    wire cout;

    reg [3:0] launched_a, launched_b;
    reg [4:0] expected;
    reg valid;
    integer vector, checked_count;

    always #5 clk = ~clk;

    cla4_dff dut(
        .sum(sum),
        .cout(cout),
        .a(a),
        .b(b),
        .cin(cin),
        .clk(clk)
    );

    always @(posedge clk) begin
        // A and B come from the preceding launch. Cin is live at capture.
        expected = {1'b0, launched_a} + {1'b0, launched_b} + cin;
        launched_a = a;
        launched_b = b;
        #1;
        if (valid) begin
            if ({cout, sum} !== expected) begin
                $display("FAIL vector %0d: got %h, expected %h", checked_count,
                         {cout, sum}, expected);
                $finish;
            end
            checked_count = checked_count + 1;
        end
        valid = 1;
    end

    initial begin
        $dumpfile("sim/cla4_dff.vcd");
        $dumpvars(0, tb_cla4_dff);
        clk = 0;
        cin = 0;
        valid = 0;
        checked_count = 0;

        // Directed case F + 0 + 1. Cin rises only after A and B launch.
        a = 4'hf;
        b = 0;
        @(posedge clk);
        #0.100 cin = 1;
        @(negedge clk);

        for (vector = 0; vector < 512; vector = vector + 1) begin
            {a, b} = vector[8:1];
            @(posedge clk);
            #0.100 cin = vector[0];
            @(negedge clk);
        end
        @(posedge clk);
        #2;
        if (checked_count != 513) begin
            $display("FAIL: checked %0d results", checked_count);
            $finish;
        end
        $display("PASS: directed live-Cin case and all 512 combinations");
        $finish;
    end
endmodule
