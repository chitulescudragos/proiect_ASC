.globl main
.data
L0:
    .long 2147483648
L1:
    .asciz "%llu\n"
.text
main:
    movl L0, %eax
    xorl %edx, %edx
    bsrl %eax, %ecx
    movl $1, %eax
    je L2
    shll %cl, %eax
    addl %eax, %eax
    adcl $0, %edx
L2:
    pushl %edx
    pushl %eax
    pushl $L1
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
