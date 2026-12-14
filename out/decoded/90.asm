.data
patrat:
    .float 9.0
exponent:
    .float 1.0
radical:
    .space 8
format:
    .asciz "sqrtf(9) = %.6f, expf(1) = %.6f\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    flds patrat
    fstps (%esp)
    call sqrtf
    fstpl radical
    flds exponent
    fstps (%esp)
    call expf
    subl $32, %esp
    fstpl 12(%esp)
    fldl radical
    fstpl 4(%esp)
    movl $format, (%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
