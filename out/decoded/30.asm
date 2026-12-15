.globl main
.data
L0:
    .long -4, 7, 7, 9, -5, 9, 3, 9
L1:
    .asciz "Maxim = %d, apariții = %u\n"
.text
main:
    movl L0, %eax
    movl $1, %edx
    movl $1, %ecx
L2:
    cmpl $8, %ecx
    jae L5
    cmpl %eax, L0(, %ecx, 4)
    jl L4
    je L3
    movl L0(, %ecx, 4), %eax
    movl $1, %edx
    jmp L4
L3:
    incl %edx
L4:
    incl %ecx
    jmp L2
L5:
    pushl %edx
    pushl %eax
    pushl $L1
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
