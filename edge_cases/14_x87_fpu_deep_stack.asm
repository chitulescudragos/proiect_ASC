.data
f_x:    .float 2.25
f_y:    .float 1.75
        .balign 8
d_a:    .double 16.0
d_b:    .double 3.5
i_k:    .long 5

.bss
res_s:  .space 4
        .balign 8
res_d:  .space 8

.text
.globl main
main:
    fldz
    fld1
    fldpi
    flds  f_x
    fldl  d_a
    fildl i_k

    # Stack now has 6 elements deep: st(0)=5, st(1)=16, st(2)=2.25, st(3)=pi, st(4)=1, st(5)=0
    fxch  %st(1)
    fsqrt
    fadds f_y
    fsubp %st, %st(1)
    fabs
    fchs
    fmull d_b
    fdivp %st, %st(1)
    fstps res_s

    # Compare remaining st(0) vs st(1) and drain stack cleanly
    fucomip %st(1), %st
    fstpl res_d
    fstpl res_d

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
