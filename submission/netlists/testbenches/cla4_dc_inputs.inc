Vdd vdd 0 1.8
Vvector vector 0 0

* The sweep index packs A, B, and Cin in bits [8:5], [4:1], and [0].
.func input_bit(index, weight) {1.8*(floor(index/weight)-2*floor(index/(2*weight)))}
Ba0 a0 0 V={input_bit(v(vector), 32)}
Ba1 a1 0 V={input_bit(v(vector), 64)}
Ba2 a2 0 V={input_bit(v(vector), 128)}
Ba3 a3 0 V={input_bit(v(vector), 256)}
Bb0 b0 0 V={input_bit(v(vector), 2)}
Bb1 b1 0 V={input_bit(v(vector), 4)}
Bb2 b2 0 V={input_bit(v(vector), 8)}
Bb3 b3 0 V={input_bit(v(vector), 16)}
Bcin cin 0 V={input_bit(v(vector), 1)}
