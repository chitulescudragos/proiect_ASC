.globl main
.data
L0:
    .long 23
L1:
    .word 23
L2:
    .word 7
L3:
    .asciz "Ana"
L4:
    .asciz "Numarul de afisat este: %ld\n"
L5:
    .asciz "Numarul de afisat este: %d\n"
L6:
    .asciz "Suma numerelor %hu si %hu este %hu\n"
L7:
    .asciz "Numele studentului cu cea mai mare medie este %s\n"
.text
main:
    pushl %ebp
    movl %esp, %ebp
    pushl L0
    pushl $L4
    call printf
    addl $8, %esp
    pushl L0
    pushl $L5
    call printf
    addl $8, %esp
    movzwl L1, %eax
    movzwl L2, %ecx
    leal (%eax, %ecx), %edx
    subl $8, %esp
    pushl %edx
    pushl %ecx
    pushl %eax
    pushl $L6
    call printf
    addl $24, %esp
    pushl $L3
    pushl $L7
    call printf
    xorl %eax, %eax
    leave
    ret
