.data
b_arr:  .byte 0, 1, 2, 3, 4, 5, 6, 7, -1, -2, -128, 127, 0xaa, 0x55, 0xff
        .balign 2
w_arr:  .word 100, 200, 300, 400, -100, -200, 0x1234, 0x5678
s_arr:  .short -32768, -1, 0, 1, 32767, 0x7fff, 0x00ff
        .balign 4
l_arr:  .long 0, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024
        .long -1, -100, -1000, -100000, 0xdeadbeef, 0xcafebabe
f_arr:  .float 0.0, 1.0, -1.0, 3.1415927, -2.7182818, 12345.625, 0.0009765625
        .balign 8
q_arr:  .quad 0, 1, -1, 0x0102030405060708, 0x1122334455667788, 0x7fffffffffffffff
d_arr:  .double 0.0, 1.0, -1.0, 3.141592653589793, 2.718281828459045, -1e12, 1e-9
        .balign 16
vec16:  .long 0x11111111, 0x22222222, 0x33333333, 0x44444444
        .float 1.25, 2.5, 3.75, 5.0

.section .rodata
        .balign 8
ro_tbl: .double 0.5, 0.25, 0.125, 0.0625
ro_lbl: .asciz "DATA_DOMINATED_BLOCK"

.text
.globl main
main:
    movl l_arr, %eax
    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
