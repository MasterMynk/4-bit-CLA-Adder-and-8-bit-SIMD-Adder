* Create the PWL sources and .tran command with tb_cla4_static.py prepare.
.include "../../ngspice_data/tb_cla4_static_stimulus.inc"

Vdd vdd 0 1.8

Xpre_a0 a0_pre a0_src vdd 0 NOT WF=1
Xdrv_a0 a0 a0_pre vdd 0 NOT WF=4

Xpre_a1 a1_pre a1_src vdd 0 NOT WF=1
Xdrv_a1 a1 a1_pre vdd 0 NOT WF=4

Xpre_a2 a2_pre a2_src vdd 0 NOT WF=1
Xdrv_a2 a2 a2_pre vdd 0 NOT WF=4

Xpre_a3 a3_pre a3_src vdd 0 NOT WF=1
Xdrv_a3 a3 a3_pre vdd 0 NOT WF=4

Xpre_b0 b0_pre b0_src vdd 0 NOT WF=1
Xdrv_b0 b0 b0_pre vdd 0 NOT WF=4

Xpre_b1 b1_pre b1_src vdd 0 NOT WF=1
Xdrv_b1 b1 b1_pre vdd 0 NOT WF=4

Xpre_b2 b2_pre b2_src vdd 0 NOT WF=1
Xdrv_b2 b2 b2_pre vdd 0 NOT WF=4

Xpre_b3 b3_pre b3_src vdd 0 NOT WF=1
Xdrv_b3 b3 b3_pre vdd 0 NOT WF=4

Xpre_cin cin_pre cin_src vdd 0 NOT WF=1
Xdrv_cin cin cin_pre vdd 0 NOT WF=4
