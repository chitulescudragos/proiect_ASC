.data
n:
    .long 2147483648
format:
    .asciz "%llu\n"
.text
.globl main
main:
    movl n, %eax
    xorl %edx, %edx
    bsrl %eax, %ecx
    movl $1, %eax
    jz rezultat
    shll %cl, %eax
    addl %eax, %eax
    adcl $0, %edx
rezultat:
    pushl %edx
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
