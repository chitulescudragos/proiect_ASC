.section .rodata
ro_msg_0: .asciz "Stage block #0: gigantic x86-32 stress program\n"
ro_msg_1: .asciz "Stage block #1: gigantic x86-32 stress program\n"
ro_msg_2: .asciz "Stage block #2: gigantic x86-32 stress program\n"
ro_msg_3: .asciz "Stage block #3: gigantic x86-32 stress program\n"
ro_msg_4: .asciz "Stage block #4: gigantic x86-32 stress program\n"
ro_msg_5: .asciz "Stage block #5: gigantic x86-32 stress program\n"
ro_msg_6: .asciz "Stage block #6: gigantic x86-32 stress program\n"
ro_msg_7: .asciz "Stage block #7: gigantic x86-32 stress program\n"

.data
big_data:
    .long -500, -487, -474, -461, -448, -435, -422, -409
    .long -396, -383, -370, -357, -344, -331, -318, -305
    .long -292, -279, -266, -253, -240, -227, -214, -201
    .long -188, -175, -162, -149, -136, -123, -110, -97
    .long -84, -71, -58, -45, -32, -19, -6, 7
    .long 20, 33, 46, 59, 72, 85, 98, 111
    .long 124, 137, 150, 163, 176, 189, 202, 215
    .long 228, 241, 254, 267, 280, 293, 306, 319
    .long 332, 345, 358, 371, 384, 397, 410, 423
    .long 436, 449, 462, 475, 488, 501, 514, 527
    .long 540, 553, 566, 579, 592, 605, 618, 631
    .long 644, 657, 670, 683, 696, 709, 722, 735
    .long 748, 761, 774, 787, 800, 813, 826, 839
    .long 852, 865, 878, 891, 904, 917, 930, 943
    .long 956, 969, 982, 995, 1008, 1021, 1034, 1047
    .long 1060, 1073, 1086, 1099, 1112, 1125, 1138, 1151
    .long 1164, 1177, 1190, 1203, 1216, 1229, 1242, 1255
    .long 1268, 1281, 1294, 1307, 1320, 1333, 1346, 1359
    .long 1372, 1385, 1398, 1411, 1424, 1437, 1450, 1463
    .long 1476, 1489, 1502, 1515, 1528, 1541, 1554, 1567
    .long 1580, 1593, 1606, 1619, 1632, 1645, 1658, 1671
    .long 1684, 1697, 1710, 1723, 1736, 1749, 1762, 1775
    .long 1788, 1801, 1814, 1827, 1840, 1853, 1866, 1879
    .long 1892, 1905, 1918, 1931, 1944, 1957, 1970, 1983
    .long 1996, 2009, 2022, 2035, 2048, 2061, 2074, 2087
    .long 2100, 2113, 2126, 2139, 2152, 2165, 2178, 2191
    .long 2204, 2217, 2230, 2243, 2256, 2269, 2282, 2295
    .long 2308, 2321, 2334, 2347, 2360, 2373, 2386, 2399
    .long 2412, 2425, 2438, 2451, 2464, 2477, 2490, 2503
    .long 2516, 2529, 2542, 2555, 2568, 2581, 2594, 2607
    .long 2620, 2633, 2646, 2659, 2672, 2685, 2698, 2711
    .long 2724, 2737, 2750, 2763, 2776, 2789, 2802, 2815
acc_res: .long 0

.bss
work_arr: .space 1024

.text
.globl main

mix_block:
    pushl %ebp
    movl  %esp, %ebp
    movl  8(%ebp), %eax
    xorl  12(%ebp), %eax
    imull $31, %eax, %eax
    addl  $17, %eax
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    movl  $1, %eax
    testl %eax, %eax
    jz    gigantic_end

    # Nested loops over big_data -> work_arr
    xorl  %esi, %esi
outer_loop:
    cmpl  $16, %esi
    jge   after_nested
    xorl  %edi, %edi
inner_loop:
    cmpl  $16, %edi
    jge   outer_next
    movl  %esi, %ecx
    shll  $4, %ecx
    addl  %edi, %ecx
    movl  big_data(,%ecx,4), %edx
    addl  %edx, %eax
    movl  %eax, work_arr(,%ecx,4)
    incl  %edi
    jmp   inner_loop
outer_next:
    incl  %esi
    jmp   outer_loop

after_nested:
    movl  $0x1234, %ebx
    movl  $0x5678, %ecx
    movl  $0x9abc, %edx
    movl  $0x00ff, %esi
    movl  $0x0f0f, %edi
stage_000:
    addl  $3, %eax
    xorl  %ebx, %eax
    subl  $8, %ebx
    leal  8(%eax,%ecx,2), %ecx
    shll  $1, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+0
    cmpl  $-1, %eax
    je    gigantic_end
stage_001:
    addl  $20, %ebx
    xorl  %ecx, %ebx
    subl  $37, %ecx
    leal  37(%ebx,%edx,2), %edx
    shll  $2, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+4
    cmpl  $-1, %ebx
    je    gigantic_end
stage_002:
    addl  $37, %ecx
    xorl  %edx, %ecx
    subl  $66, %edx
    leal  66(%ecx,%esi,2), %esi
    shll  $3, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+8
    cmpl  $-1, %ecx
    je    gigantic_end
stage_003:
    addl  $54, %edx
    xorl  %esi, %edx
    subl  $95, %esi
    leal  95(%edx,%edi,2), %edi
    shll  $4, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+12
    cmpl  $-1, %edx
    je    gigantic_end
stage_004:
    addl  $71, %esi
    xorl  %edi, %esi
    subl  $4, %edi
    leal  4(%esi,%eax,2), %eax
    shll  $5, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+16
    cmpl  $-1, %esi
    je    gigantic_end
stage_005:
    addl  $88, %edi
    xorl  %eax, %edi
    subl  $33, %eax
    leal  33(%edi,%ebx,2), %ebx
    shll  $1, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+20
    cmpl  $-1, %edi
    je    gigantic_end
stage_006:
    addl  $105, %eax
    xorl  %ebx, %eax
    subl  $62, %ebx
    leal  62(%eax,%ecx,2), %ecx
    shll  $2, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+24
    cmpl  $-1, %eax
    je    gigantic_end
stage_007:
    addl  $122, %ebx
    xorl  %ecx, %ebx
    subl  $91, %ecx
    leal  91(%ebx,%edx,2), %edx
    shll  $3, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+28
    cmpl  $-1, %ebx
    je    gigantic_end
stage_008:
    addl  $139, %ecx
    xorl  %edx, %ecx
    subl  $120, %edx
    leal  120(%ecx,%esi,2), %esi
    shll  $4, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+32
    cmpl  $-1, %ecx
    je    gigantic_end
stage_009:
    addl  $156, %edx
    xorl  %esi, %edx
    subl  $29, %esi
    leal  29(%edx,%edi,2), %edi
    shll  $5, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+36
    cmpl  $-1, %edx
    je    gigantic_end
stage_010:
    addl  $173, %esi
    xorl  %edi, %esi
    subl  $58, %edi
    leal  58(%esi,%eax,2), %eax
    shll  $1, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+40
    cmpl  $-1, %esi
    je    gigantic_end
stage_011:
    addl  $190, %edi
    xorl  %eax, %edi
    subl  $87, %eax
    leal  87(%edi,%ebx,2), %ebx
    shll  $2, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+44
    cmpl  $-1, %edi
    je    gigantic_end
stage_012:
    addl  $207, %eax
    xorl  %ebx, %eax
    subl  $116, %ebx
    leal  116(%eax,%ecx,2), %ecx
    shll  $3, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+48
    cmpl  $-1, %eax
    je    gigantic_end
stage_013:
    addl  $224, %ebx
    xorl  %ecx, %ebx
    subl  $25, %ecx
    leal  25(%ebx,%edx,2), %edx
    shll  $4, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+52
    cmpl  $-1, %ebx
    je    gigantic_end
stage_014:
    addl  $241, %ecx
    xorl  %edx, %ecx
    subl  $54, %edx
    leal  54(%ecx,%esi,2), %esi
    shll  $5, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+56
    cmpl  $-1, %ecx
    je    gigantic_end
stage_015:
    addl  $258, %edx
    xorl  %esi, %edx
    subl  $83, %esi
    leal  83(%edx,%edi,2), %edi
    shll  $1, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+60
    cmpl  $-1, %edx
    je    gigantic_end
stage_016:
    addl  $275, %esi
    xorl  %edi, %esi
    subl  $112, %edi
    leal  112(%esi,%eax,2), %eax
    shll  $2, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+64
    cmpl  $-1, %esi
    je    gigantic_end
stage_017:
    addl  $292, %edi
    xorl  %eax, %edi
    subl  $21, %eax
    leal  21(%edi,%ebx,2), %ebx
    shll  $3, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+68
    cmpl  $-1, %edi
    je    gigantic_end
stage_018:
    addl  $309, %eax
    xorl  %ebx, %eax
    subl  $50, %ebx
    leal  50(%eax,%ecx,2), %ecx
    shll  $4, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+72
    cmpl  $-1, %eax
    je    gigantic_end
stage_019:
    addl  $326, %ebx
    xorl  %ecx, %ebx
    subl  $79, %ecx
    leal  79(%ebx,%edx,2), %edx
    shll  $5, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+76
    cmpl  $-1, %ebx
    je    gigantic_end
stage_020:
    addl  $343, %ecx
    xorl  %edx, %ecx
    subl  $108, %edx
    leal  108(%ecx,%esi,2), %esi
    shll  $1, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+80
    cmpl  $-1, %ecx
    je    gigantic_end
stage_021:
    addl  $360, %edx
    xorl  %esi, %edx
    subl  $17, %esi
    leal  17(%edx,%edi,2), %edi
    shll  $2, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+84
    cmpl  $-1, %edx
    je    gigantic_end
stage_022:
    addl  $377, %esi
    xorl  %edi, %esi
    subl  $46, %edi
    leal  46(%esi,%eax,2), %eax
    shll  $3, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+88
    cmpl  $-1, %esi
    je    gigantic_end
stage_023:
    addl  $394, %edi
    xorl  %eax, %edi
    subl  $75, %eax
    leal  75(%edi,%ebx,2), %ebx
    shll  $4, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+92
    cmpl  $-1, %edi
    je    gigantic_end
stage_024:
    addl  $411, %eax
    xorl  %ebx, %eax
    subl  $104, %ebx
    leal  104(%eax,%ecx,2), %ecx
    shll  $5, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+96
    pushl %ebx
    pushl %eax
    call  mix_block
    addl  $8, %esp
stage_025:
    addl  $428, %ebx
    xorl  %ecx, %ebx
    subl  $13, %ecx
    leal  13(%ebx,%edx,2), %edx
    shll  $1, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+100
    cmpl  $-1, %ebx
    je    gigantic_end
stage_026:
    addl  $445, %ecx
    xorl  %edx, %ecx
    subl  $42, %edx
    leal  42(%ecx,%esi,2), %esi
    shll  $2, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+104
    cmpl  $-1, %ecx
    je    gigantic_end
stage_027:
    addl  $462, %edx
    xorl  %esi, %edx
    subl  $71, %esi
    leal  71(%edx,%edi,2), %edi
    shll  $3, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+108
    cmpl  $-1, %edx
    je    gigantic_end
stage_028:
    addl  $479, %esi
    xorl  %edi, %esi
    subl  $100, %edi
    leal  100(%esi,%eax,2), %eax
    shll  $4, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+112
    cmpl  $-1, %esi
    je    gigantic_end
stage_029:
    addl  $496, %edi
    xorl  %eax, %edi
    subl  $9, %eax
    leal  9(%edi,%ebx,2), %ebx
    shll  $5, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+116
    cmpl  $-1, %edi
    je    gigantic_end
stage_030:
    addl  $513, %eax
    xorl  %ebx, %eax
    subl  $38, %ebx
    leal  38(%eax,%ecx,2), %ecx
    shll  $1, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+120
    cmpl  $-1, %eax
    je    gigantic_end
stage_031:
    addl  $530, %ebx
    xorl  %ecx, %ebx
    subl  $67, %ecx
    leal  67(%ebx,%edx,2), %edx
    shll  $2, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+124
    cmpl  $-1, %ebx
    je    gigantic_end
stage_032:
    addl  $547, %ecx
    xorl  %edx, %ecx
    subl  $96, %edx
    leal  96(%ecx,%esi,2), %esi
    shll  $3, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+128
    cmpl  $-1, %ecx
    je    gigantic_end
stage_033:
    addl  $564, %edx
    xorl  %esi, %edx
    subl  $5, %esi
    leal  5(%edx,%edi,2), %edi
    shll  $4, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+132
    cmpl  $-1, %edx
    je    gigantic_end
stage_034:
    addl  $581, %esi
    xorl  %edi, %esi
    subl  $34, %edi
    leal  34(%esi,%eax,2), %eax
    shll  $5, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+136
    cmpl  $-1, %esi
    je    gigantic_end
stage_035:
    addl  $598, %edi
    xorl  %eax, %edi
    subl  $63, %eax
    leal  63(%edi,%ebx,2), %ebx
    shll  $1, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+140
    cmpl  $-1, %edi
    je    gigantic_end
stage_036:
    addl  $615, %eax
    xorl  %ebx, %eax
    subl  $92, %ebx
    leal  92(%eax,%ecx,2), %ecx
    shll  $2, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+144
    cmpl  $-1, %eax
    je    gigantic_end
stage_037:
    addl  $632, %ebx
    xorl  %ecx, %ebx
    subl  $1, %ecx
    leal  1(%ebx,%edx,2), %edx
    shll  $3, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+148
    cmpl  $-1, %ebx
    je    gigantic_end
stage_038:
    addl  $649, %ecx
    xorl  %edx, %ecx
    subl  $30, %edx
    leal  30(%ecx,%esi,2), %esi
    shll  $4, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+152
    cmpl  $-1, %ecx
    je    gigantic_end
stage_039:
    addl  $666, %edx
    xorl  %esi, %edx
    subl  $59, %esi
    leal  59(%edx,%edi,2), %edi
    shll  $5, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+156
    cmpl  $-1, %edx
    je    gigantic_end
stage_040:
    addl  $683, %esi
    xorl  %edi, %esi
    subl  $88, %edi
    leal  88(%esi,%eax,2), %eax
    shll  $1, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+160
    cmpl  $-1, %esi
    je    gigantic_end
stage_041:
    addl  $700, %edi
    xorl  %eax, %edi
    subl  $117, %eax
    leal  117(%edi,%ebx,2), %ebx
    shll  $2, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+164
    cmpl  $-1, %edi
    je    gigantic_end
stage_042:
    addl  $717, %eax
    xorl  %ebx, %eax
    subl  $26, %ebx
    leal  26(%eax,%ecx,2), %ecx
    shll  $3, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+168
    cmpl  $-1, %eax
    je    gigantic_end
stage_043:
    addl  $734, %ebx
    xorl  %ecx, %ebx
    subl  $55, %ecx
    leal  55(%ebx,%edx,2), %edx
    shll  $4, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+172
    cmpl  $-1, %ebx
    je    gigantic_end
stage_044:
    addl  $751, %ecx
    xorl  %edx, %ecx
    subl  $84, %edx
    leal  84(%ecx,%esi,2), %esi
    shll  $5, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+176
    cmpl  $-1, %ecx
    je    gigantic_end
stage_045:
    addl  $768, %edx
    xorl  %esi, %edx
    subl  $113, %esi
    leal  113(%edx,%edi,2), %edi
    shll  $1, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+180
    cmpl  $-1, %edx
    je    gigantic_end
stage_046:
    addl  $785, %esi
    xorl  %edi, %esi
    subl  $22, %edi
    leal  22(%esi,%eax,2), %eax
    shll  $2, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+184
    cmpl  $-1, %esi
    je    gigantic_end
stage_047:
    addl  $802, %edi
    xorl  %eax, %edi
    subl  $51, %eax
    leal  51(%edi,%ebx,2), %ebx
    shll  $3, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+188
    cmpl  $-1, %edi
    je    gigantic_end
stage_048:
    addl  $819, %eax
    xorl  %ebx, %eax
    subl  $80, %ebx
    leal  80(%eax,%ecx,2), %ecx
    shll  $4, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+192
    cmpl  $-1, %eax
    je    gigantic_end
stage_049:
    addl  $836, %ebx
    xorl  %ecx, %ebx
    subl  $109, %ecx
    leal  109(%ebx,%edx,2), %edx
    shll  $5, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+196
    pushl %ecx
    pushl %ebx
    call  mix_block
    addl  $8, %esp
stage_050:
    addl  $853, %ecx
    xorl  %edx, %ecx
    subl  $18, %edx
    leal  18(%ecx,%esi,2), %esi
    shll  $1, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+200
    cmpl  $-1, %ecx
    je    gigantic_end
stage_051:
    addl  $870, %edx
    xorl  %esi, %edx
    subl  $47, %esi
    leal  47(%edx,%edi,2), %edi
    shll  $2, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+204
    cmpl  $-1, %edx
    je    gigantic_end
stage_052:
    addl  $887, %esi
    xorl  %edi, %esi
    subl  $76, %edi
    leal  76(%esi,%eax,2), %eax
    shll  $3, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+208
    cmpl  $-1, %esi
    je    gigantic_end
stage_053:
    addl  $904, %edi
    xorl  %eax, %edi
    subl  $105, %eax
    leal  105(%edi,%ebx,2), %ebx
    shll  $4, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+212
    cmpl  $-1, %edi
    je    gigantic_end
stage_054:
    addl  $921, %eax
    xorl  %ebx, %eax
    subl  $14, %ebx
    leal  14(%eax,%ecx,2), %ecx
    shll  $5, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+216
    cmpl  $-1, %eax
    je    gigantic_end
stage_055:
    addl  $938, %ebx
    xorl  %ecx, %ebx
    subl  $43, %ecx
    leal  43(%ebx,%edx,2), %edx
    shll  $1, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+220
    cmpl  $-1, %ebx
    je    gigantic_end
stage_056:
    addl  $955, %ecx
    xorl  %edx, %ecx
    subl  $72, %edx
    leal  72(%ecx,%esi,2), %esi
    shll  $2, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+224
    cmpl  $-1, %ecx
    je    gigantic_end
stage_057:
    addl  $972, %edx
    xorl  %esi, %edx
    subl  $101, %esi
    leal  101(%edx,%edi,2), %edi
    shll  $3, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+228
    cmpl  $-1, %edx
    je    gigantic_end
stage_058:
    addl  $989, %esi
    xorl  %edi, %esi
    subl  $10, %edi
    leal  10(%esi,%eax,2), %eax
    shll  $4, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+232
    cmpl  $-1, %esi
    je    gigantic_end
stage_059:
    addl  $1006, %edi
    xorl  %eax, %edi
    subl  $39, %eax
    leal  39(%edi,%ebx,2), %ebx
    shll  $5, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+236
    cmpl  $-1, %edi
    je    gigantic_end
stage_060:
    addl  $1023, %eax
    xorl  %ebx, %eax
    subl  $68, %ebx
    leal  68(%eax,%ecx,2), %ecx
    shll  $1, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+240
    cmpl  $-1, %eax
    je    gigantic_end
stage_061:
    addl  $1040, %ebx
    xorl  %ecx, %ebx
    subl  $97, %ecx
    leal  97(%ebx,%edx,2), %edx
    shll  $2, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+244
    cmpl  $-1, %ebx
    je    gigantic_end
stage_062:
    addl  $1057, %ecx
    xorl  %edx, %ecx
    subl  $6, %edx
    leal  6(%ecx,%esi,2), %esi
    shll  $3, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+248
    cmpl  $-1, %ecx
    je    gigantic_end
stage_063:
    addl  $1074, %edx
    xorl  %esi, %edx
    subl  $35, %esi
    leal  35(%edx,%edi,2), %edi
    shll  $4, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+252
    cmpl  $-1, %edx
    je    gigantic_end
stage_064:
    addl  $1091, %esi
    xorl  %edi, %esi
    subl  $64, %edi
    leal  64(%esi,%eax,2), %eax
    shll  $5, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+256
    cmpl  $-1, %esi
    je    gigantic_end
stage_065:
    addl  $1108, %edi
    xorl  %eax, %edi
    subl  $93, %eax
    leal  93(%edi,%ebx,2), %ebx
    shll  $1, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+260
    cmpl  $-1, %edi
    je    gigantic_end
stage_066:
    addl  $1125, %eax
    xorl  %ebx, %eax
    subl  $2, %ebx
    leal  2(%eax,%ecx,2), %ecx
    shll  $2, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+264
    cmpl  $-1, %eax
    je    gigantic_end
stage_067:
    addl  $1142, %ebx
    xorl  %ecx, %ebx
    subl  $31, %ecx
    leal  31(%ebx,%edx,2), %edx
    shll  $3, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+268
    cmpl  $-1, %ebx
    je    gigantic_end
stage_068:
    addl  $1159, %ecx
    xorl  %edx, %ecx
    subl  $60, %edx
    leal  60(%ecx,%esi,2), %esi
    shll  $4, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+272
    cmpl  $-1, %ecx
    je    gigantic_end
stage_069:
    addl  $1176, %edx
    xorl  %esi, %edx
    subl  $89, %esi
    leal  89(%edx,%edi,2), %edi
    shll  $5, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+276
    cmpl  $-1, %edx
    je    gigantic_end
stage_070:
    addl  $1193, %esi
    xorl  %edi, %esi
    subl  $118, %edi
    leal  118(%esi,%eax,2), %eax
    shll  $1, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+280
    cmpl  $-1, %esi
    je    gigantic_end
stage_071:
    addl  $1210, %edi
    xorl  %eax, %edi
    subl  $27, %eax
    leal  27(%edi,%ebx,2), %ebx
    shll  $2, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+284
    cmpl  $-1, %edi
    je    gigantic_end
stage_072:
    addl  $1227, %eax
    xorl  %ebx, %eax
    subl  $56, %ebx
    leal  56(%eax,%ecx,2), %ecx
    shll  $3, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+288
    cmpl  $-1, %eax
    je    gigantic_end
stage_073:
    addl  $1244, %ebx
    xorl  %ecx, %ebx
    subl  $85, %ecx
    leal  85(%ebx,%edx,2), %edx
    shll  $4, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+292
    cmpl  $-1, %ebx
    je    gigantic_end
stage_074:
    addl  $1261, %ecx
    xorl  %edx, %ecx
    subl  $114, %edx
    leal  114(%ecx,%esi,2), %esi
    shll  $5, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+296
    pushl %edx
    pushl %ecx
    call  mix_block
    addl  $8, %esp
stage_075:
    addl  $1278, %edx
    xorl  %esi, %edx
    subl  $23, %esi
    leal  23(%edx,%edi,2), %edi
    shll  $1, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+300
    cmpl  $-1, %edx
    je    gigantic_end
stage_076:
    addl  $1295, %esi
    xorl  %edi, %esi
    subl  $52, %edi
    leal  52(%esi,%eax,2), %eax
    shll  $2, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+304
    cmpl  $-1, %esi
    je    gigantic_end
stage_077:
    addl  $1312, %edi
    xorl  %eax, %edi
    subl  $81, %eax
    leal  81(%edi,%ebx,2), %ebx
    shll  $3, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+308
    cmpl  $-1, %edi
    je    gigantic_end
stage_078:
    addl  $1329, %eax
    xorl  %ebx, %eax
    subl  $110, %ebx
    leal  110(%eax,%ecx,2), %ecx
    shll  $4, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+312
    cmpl  $-1, %eax
    je    gigantic_end
stage_079:
    addl  $1346, %ebx
    xorl  %ecx, %ebx
    subl  $19, %ecx
    leal  19(%ebx,%edx,2), %edx
    shll  $5, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+316
    cmpl  $-1, %ebx
    je    gigantic_end
stage_080:
    addl  $1363, %ecx
    xorl  %edx, %ecx
    subl  $48, %edx
    leal  48(%ecx,%esi,2), %esi
    shll  $1, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+320
    cmpl  $-1, %ecx
    je    gigantic_end
stage_081:
    addl  $1380, %edx
    xorl  %esi, %edx
    subl  $77, %esi
    leal  77(%edx,%edi,2), %edi
    shll  $2, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+324
    cmpl  $-1, %edx
    je    gigantic_end
stage_082:
    addl  $1397, %esi
    xorl  %edi, %esi
    subl  $106, %edi
    leal  106(%esi,%eax,2), %eax
    shll  $3, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+328
    cmpl  $-1, %esi
    je    gigantic_end
stage_083:
    addl  $1414, %edi
    xorl  %eax, %edi
    subl  $15, %eax
    leal  15(%edi,%ebx,2), %ebx
    shll  $4, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+332
    cmpl  $-1, %edi
    je    gigantic_end
stage_084:
    addl  $1431, %eax
    xorl  %ebx, %eax
    subl  $44, %ebx
    leal  44(%eax,%ecx,2), %ecx
    shll  $5, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+336
    cmpl  $-1, %eax
    je    gigantic_end
stage_085:
    addl  $1448, %ebx
    xorl  %ecx, %ebx
    subl  $73, %ecx
    leal  73(%ebx,%edx,2), %edx
    shll  $1, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+340
    cmpl  $-1, %ebx
    je    gigantic_end
stage_086:
    addl  $1465, %ecx
    xorl  %edx, %ecx
    subl  $102, %edx
    leal  102(%ecx,%esi,2), %esi
    shll  $2, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+344
    cmpl  $-1, %ecx
    je    gigantic_end
stage_087:
    addl  $1482, %edx
    xorl  %esi, %edx
    subl  $11, %esi
    leal  11(%edx,%edi,2), %edi
    shll  $3, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+348
    cmpl  $-1, %edx
    je    gigantic_end
stage_088:
    addl  $1499, %esi
    xorl  %edi, %esi
    subl  $40, %edi
    leal  40(%esi,%eax,2), %eax
    shll  $4, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+352
    cmpl  $-1, %esi
    je    gigantic_end
stage_089:
    addl  $1516, %edi
    xorl  %eax, %edi
    subl  $69, %eax
    leal  69(%edi,%ebx,2), %ebx
    shll  $5, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+356
    cmpl  $-1, %edi
    je    gigantic_end
stage_090:
    addl  $1533, %eax
    xorl  %ebx, %eax
    subl  $98, %ebx
    leal  98(%eax,%ecx,2), %ecx
    shll  $1, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+360
    cmpl  $-1, %eax
    je    gigantic_end
stage_091:
    addl  $1550, %ebx
    xorl  %ecx, %ebx
    subl  $7, %ecx
    leal  7(%ebx,%edx,2), %edx
    shll  $2, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+364
    cmpl  $-1, %ebx
    je    gigantic_end
stage_092:
    addl  $1567, %ecx
    xorl  %edx, %ecx
    subl  $36, %edx
    leal  36(%ecx,%esi,2), %esi
    shll  $3, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+368
    cmpl  $-1, %ecx
    je    gigantic_end
stage_093:
    addl  $1584, %edx
    xorl  %esi, %edx
    subl  $65, %esi
    leal  65(%edx,%edi,2), %edi
    shll  $4, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+372
    cmpl  $-1, %edx
    je    gigantic_end
stage_094:
    addl  $1601, %esi
    xorl  %edi, %esi
    subl  $94, %edi
    leal  94(%esi,%eax,2), %eax
    shll  $5, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+376
    cmpl  $-1, %esi
    je    gigantic_end
stage_095:
    addl  $1618, %edi
    xorl  %eax, %edi
    subl  $3, %eax
    leal  3(%edi,%ebx,2), %ebx
    shll  $1, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+380
    cmpl  $-1, %edi
    je    gigantic_end
stage_096:
    addl  $1635, %eax
    xorl  %ebx, %eax
    subl  $32, %ebx
    leal  32(%eax,%ecx,2), %ecx
    shll  $2, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+384
    cmpl  $-1, %eax
    je    gigantic_end
stage_097:
    addl  $1652, %ebx
    xorl  %ecx, %ebx
    subl  $61, %ecx
    leal  61(%ebx,%edx,2), %edx
    shll  $3, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+388
    cmpl  $-1, %ebx
    je    gigantic_end
stage_098:
    addl  $1669, %ecx
    xorl  %edx, %ecx
    subl  $90, %edx
    leal  90(%ecx,%esi,2), %esi
    shll  $4, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+392
    cmpl  $-1, %ecx
    je    gigantic_end
stage_099:
    addl  $1686, %edx
    xorl  %esi, %edx
    subl  $119, %esi
    leal  119(%edx,%edi,2), %edi
    shll  $5, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+396
    pushl %esi
    pushl %edx
    call  mix_block
    addl  $8, %esp
stage_100:
    addl  $1703, %esi
    xorl  %edi, %esi
    subl  $28, %edi
    leal  28(%esi,%eax,2), %eax
    shll  $1, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+400
    cmpl  $-1, %esi
    je    gigantic_end
stage_101:
    addl  $1720, %edi
    xorl  %eax, %edi
    subl  $57, %eax
    leal  57(%edi,%ebx,2), %ebx
    shll  $2, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+404
    cmpl  $-1, %edi
    je    gigantic_end
stage_102:
    addl  $1737, %eax
    xorl  %ebx, %eax
    subl  $86, %ebx
    leal  86(%eax,%ecx,2), %ecx
    shll  $3, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+408
    cmpl  $-1, %eax
    je    gigantic_end
stage_103:
    addl  $1754, %ebx
    xorl  %ecx, %ebx
    subl  $115, %ecx
    leal  115(%ebx,%edx,2), %edx
    shll  $4, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+412
    cmpl  $-1, %ebx
    je    gigantic_end
stage_104:
    addl  $1771, %ecx
    xorl  %edx, %ecx
    subl  $24, %edx
    leal  24(%ecx,%esi,2), %esi
    shll  $5, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+416
    cmpl  $-1, %ecx
    je    gigantic_end
stage_105:
    addl  $1788, %edx
    xorl  %esi, %edx
    subl  $53, %esi
    leal  53(%edx,%edi,2), %edi
    shll  $1, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+420
    cmpl  $-1, %edx
    je    gigantic_end
stage_106:
    addl  $1805, %esi
    xorl  %edi, %esi
    subl  $82, %edi
    leal  82(%esi,%eax,2), %eax
    shll  $2, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+424
    cmpl  $-1, %esi
    je    gigantic_end
stage_107:
    addl  $1822, %edi
    xorl  %eax, %edi
    subl  $111, %eax
    leal  111(%edi,%ebx,2), %ebx
    shll  $3, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+428
    cmpl  $-1, %edi
    je    gigantic_end
stage_108:
    addl  $1839, %eax
    xorl  %ebx, %eax
    subl  $20, %ebx
    leal  20(%eax,%ecx,2), %ecx
    shll  $4, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+432
    cmpl  $-1, %eax
    je    gigantic_end
stage_109:
    addl  $1856, %ebx
    xorl  %ecx, %ebx
    subl  $49, %ecx
    leal  49(%ebx,%edx,2), %edx
    shll  $5, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+436
    cmpl  $-1, %ebx
    je    gigantic_end
stage_110:
    addl  $1873, %ecx
    xorl  %edx, %ecx
    subl  $78, %edx
    leal  78(%ecx,%esi,2), %esi
    shll  $1, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+440
    cmpl  $-1, %ecx
    je    gigantic_end
stage_111:
    addl  $1890, %edx
    xorl  %esi, %edx
    subl  $107, %esi
    leal  107(%edx,%edi,2), %edi
    shll  $2, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+444
    cmpl  $-1, %edx
    je    gigantic_end
stage_112:
    addl  $1907, %esi
    xorl  %edi, %esi
    subl  $16, %edi
    leal  16(%esi,%eax,2), %eax
    shll  $3, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+448
    cmpl  $-1, %esi
    je    gigantic_end
stage_113:
    addl  $1924, %edi
    xorl  %eax, %edi
    subl  $45, %eax
    leal  45(%edi,%ebx,2), %ebx
    shll  $4, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+452
    cmpl  $-1, %edi
    je    gigantic_end
stage_114:
    addl  $1941, %eax
    xorl  %ebx, %eax
    subl  $74, %ebx
    leal  74(%eax,%ecx,2), %ecx
    shll  $5, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+456
    cmpl  $-1, %eax
    je    gigantic_end
stage_115:
    addl  $1958, %ebx
    xorl  %ecx, %ebx
    subl  $103, %ecx
    leal  103(%ebx,%edx,2), %edx
    shll  $1, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+460
    cmpl  $-1, %ebx
    je    gigantic_end
stage_116:
    addl  $1975, %ecx
    xorl  %edx, %ecx
    subl  $12, %edx
    leal  12(%ecx,%esi,2), %esi
    shll  $2, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+464
    cmpl  $-1, %ecx
    je    gigantic_end
stage_117:
    addl  $1992, %edx
    xorl  %esi, %edx
    subl  $41, %esi
    leal  41(%edx,%edi,2), %edi
    shll  $3, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+468
    cmpl  $-1, %edx
    je    gigantic_end
stage_118:
    addl  $2009, %esi
    xorl  %edi, %esi
    subl  $70, %edi
    leal  70(%esi,%eax,2), %eax
    shll  $4, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+472
    cmpl  $-1, %esi
    je    gigantic_end
stage_119:
    addl  $2026, %edi
    xorl  %eax, %edi
    subl  $99, %eax
    leal  99(%edi,%ebx,2), %ebx
    shll  $5, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+476
    cmpl  $-1, %edi
    je    gigantic_end
stage_120:
    addl  $2043, %eax
    xorl  %ebx, %eax
    subl  $8, %ebx
    leal  8(%eax,%ecx,2), %ecx
    shll  $1, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+480
    cmpl  $-1, %eax
    je    gigantic_end
stage_121:
    addl  $2060, %ebx
    xorl  %ecx, %ebx
    subl  $37, %ecx
    leal  37(%ebx,%edx,2), %edx
    shll  $2, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+484
    cmpl  $-1, %ebx
    je    gigantic_end
stage_122:
    addl  $2077, %ecx
    xorl  %edx, %ecx
    subl  $66, %edx
    leal  66(%ecx,%esi,2), %esi
    shll  $3, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+488
    cmpl  $-1, %ecx
    je    gigantic_end
stage_123:
    addl  $2094, %edx
    xorl  %esi, %edx
    subl  $95, %esi
    leal  95(%edx,%edi,2), %edi
    shll  $4, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+492
    cmpl  $-1, %edx
    je    gigantic_end
stage_124:
    addl  $2111, %esi
    xorl  %edi, %esi
    subl  $4, %edi
    leal  4(%esi,%eax,2), %eax
    shll  $5, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+496
    pushl %edi
    pushl %esi
    call  mix_block
    addl  $8, %esp
stage_125:
    addl  $2128, %edi
    xorl  %eax, %edi
    subl  $33, %eax
    leal  33(%edi,%ebx,2), %ebx
    shll  $1, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+500
    cmpl  $-1, %edi
    je    gigantic_end
stage_126:
    addl  $2145, %eax
    xorl  %ebx, %eax
    subl  $62, %ebx
    leal  62(%eax,%ecx,2), %ecx
    shll  $2, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+504
    cmpl  $-1, %eax
    je    gigantic_end
stage_127:
    addl  $2162, %ebx
    xorl  %ecx, %ebx
    subl  $91, %ecx
    leal  91(%ebx,%edx,2), %edx
    shll  $3, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+508
    cmpl  $-1, %ebx
    je    gigantic_end
stage_128:
    addl  $2179, %ecx
    xorl  %edx, %ecx
    subl  $120, %edx
    leal  120(%ecx,%esi,2), %esi
    shll  $4, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+512
    cmpl  $-1, %ecx
    je    gigantic_end
stage_129:
    addl  $2196, %edx
    xorl  %esi, %edx
    subl  $29, %esi
    leal  29(%edx,%edi,2), %edi
    shll  $5, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+516
    cmpl  $-1, %edx
    je    gigantic_end
stage_130:
    addl  $2213, %esi
    xorl  %edi, %esi
    subl  $58, %edi
    leal  58(%esi,%eax,2), %eax
    shll  $1, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+520
    cmpl  $-1, %esi
    je    gigantic_end
stage_131:
    addl  $2230, %edi
    xorl  %eax, %edi
    subl  $87, %eax
    leal  87(%edi,%ebx,2), %ebx
    shll  $2, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+524
    cmpl  $-1, %edi
    je    gigantic_end
stage_132:
    addl  $2247, %eax
    xorl  %ebx, %eax
    subl  $116, %ebx
    leal  116(%eax,%ecx,2), %ecx
    shll  $3, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+528
    cmpl  $-1, %eax
    je    gigantic_end
stage_133:
    addl  $2264, %ebx
    xorl  %ecx, %ebx
    subl  $25, %ecx
    leal  25(%ebx,%edx,2), %edx
    shll  $4, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+532
    cmpl  $-1, %ebx
    je    gigantic_end
stage_134:
    addl  $2281, %ecx
    xorl  %edx, %ecx
    subl  $54, %edx
    leal  54(%ecx,%esi,2), %esi
    shll  $5, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+536
    cmpl  $-1, %ecx
    je    gigantic_end
stage_135:
    addl  $2298, %edx
    xorl  %esi, %edx
    subl  $83, %esi
    leal  83(%edx,%edi,2), %edi
    shll  $1, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+540
    cmpl  $-1, %edx
    je    gigantic_end
stage_136:
    addl  $2315, %esi
    xorl  %edi, %esi
    subl  $112, %edi
    leal  112(%esi,%eax,2), %eax
    shll  $2, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+544
    cmpl  $-1, %esi
    je    gigantic_end
stage_137:
    addl  $2332, %edi
    xorl  %eax, %edi
    subl  $21, %eax
    leal  21(%edi,%ebx,2), %ebx
    shll  $3, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+548
    cmpl  $-1, %edi
    je    gigantic_end
stage_138:
    addl  $2349, %eax
    xorl  %ebx, %eax
    subl  $50, %ebx
    leal  50(%eax,%ecx,2), %ecx
    shll  $4, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+552
    cmpl  $-1, %eax
    je    gigantic_end
stage_139:
    addl  $2366, %ebx
    xorl  %ecx, %ebx
    subl  $79, %ecx
    leal  79(%ebx,%edx,2), %edx
    shll  $5, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+556
    cmpl  $-1, %ebx
    je    gigantic_end
stage_140:
    addl  $2383, %ecx
    xorl  %edx, %ecx
    subl  $108, %edx
    leal  108(%ecx,%esi,2), %esi
    shll  $1, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+560
    cmpl  $-1, %ecx
    je    gigantic_end
stage_141:
    addl  $2400, %edx
    xorl  %esi, %edx
    subl  $17, %esi
    leal  17(%edx,%edi,2), %edi
    shll  $2, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+564
    cmpl  $-1, %edx
    je    gigantic_end
stage_142:
    addl  $2417, %esi
    xorl  %edi, %esi
    subl  $46, %edi
    leal  46(%esi,%eax,2), %eax
    shll  $3, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+568
    cmpl  $-1, %esi
    je    gigantic_end
stage_143:
    addl  $2434, %edi
    xorl  %eax, %edi
    subl  $75, %eax
    leal  75(%edi,%ebx,2), %ebx
    shll  $4, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+572
    cmpl  $-1, %edi
    je    gigantic_end
stage_144:
    addl  $2451, %eax
    xorl  %ebx, %eax
    subl  $104, %ebx
    leal  104(%eax,%ecx,2), %ecx
    shll  $5, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+576
    cmpl  $-1, %eax
    je    gigantic_end
stage_145:
    addl  $2468, %ebx
    xorl  %ecx, %ebx
    subl  $13, %ecx
    leal  13(%ebx,%edx,2), %edx
    shll  $1, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+580
    cmpl  $-1, %ebx
    je    gigantic_end
stage_146:
    addl  $2485, %ecx
    xorl  %edx, %ecx
    subl  $42, %edx
    leal  42(%ecx,%esi,2), %esi
    shll  $2, %edx
    shrl  $1, %edx
    orl   $0x55, %esi
    andl  $0x7fffffff, %ecx
    movl  %ecx, work_arr+584
    cmpl  $-1, %ecx
    je    gigantic_end
stage_147:
    addl  $2502, %edx
    xorl  %esi, %edx
    subl  $71, %esi
    leal  71(%edx,%edi,2), %edi
    shll  $3, %esi
    shrl  $1, %esi
    orl   $0x55, %edi
    andl  $0x7fffffff, %edx
    movl  %edx, work_arr+588
    cmpl  $-1, %edx
    je    gigantic_end
stage_148:
    addl  $2519, %esi
    xorl  %edi, %esi
    subl  $100, %edi
    leal  100(%esi,%eax,2), %eax
    shll  $4, %edi
    shrl  $1, %edi
    orl   $0x55, %eax
    andl  $0x7fffffff, %esi
    movl  %esi, work_arr+592
    cmpl  $-1, %esi
    je    gigantic_end
stage_149:
    addl  $2536, %edi
    xorl  %eax, %edi
    subl  $9, %eax
    leal  9(%edi,%ebx,2), %ebx
    shll  $5, %eax
    shrl  $1, %eax
    orl   $0x55, %ebx
    andl  $0x7fffffff, %edi
    movl  %edi, work_arr+596
    pushl %eax
    pushl %edi
    call  mix_block
    addl  $8, %esp
stage_150:
    addl  $2553, %eax
    xorl  %ebx, %eax
    subl  $38, %ebx
    leal  38(%eax,%ecx,2), %ecx
    shll  $1, %ebx
    shrl  $1, %ebx
    orl   $0x55, %ecx
    andl  $0x7fffffff, %eax
    movl  %eax, work_arr+600
    cmpl  $-1, %eax
    je    gigantic_end
stage_151:
    addl  $2570, %ebx
    xorl  %ecx, %ebx
    subl  $67, %ecx
    leal  67(%ebx,%edx,2), %edx
    shll  $2, %ecx
    shrl  $1, %ecx
    orl   $0x55, %edx
    andl  $0x7fffffff, %ebx
    movl  %ebx, work_arr+604
    cmpl  $-1, %ebx
    je    gigantic_end

gigantic_end:
    movl  %eax, acc_res
    popl  %edi
    popl  %esi
    popl  %ebx
    leave
    movl  $1, %eax
    xorl  %ebx, %ebx
    int   $0x80
