.data
x:
    .long 99
y:
    .long 7
saisprezece:
    .long 16
format:
    .asciz "div, mul = %u\nshr, shl = %u\n"
.bss
prin_operatii:
    .space 4
prin_deplasari:
    .space 4
.text
.globl main
main:
    movl x, %eax
    xorl %edx, %edx
    divl saisprezece
    movl %eax, %ecx
    movl y, %eax
    mull saisprezece
    addl %ecx, %eax
    movl %eax, prin_operatii
    movl x, %eax
    movl y, %edx
    shrl $4, %eax
    shll $4, %edx
    addl %edx, %eax
    movl %eax, prin_deplasari
rezultat:
    pushl prin_deplasari
    pushl prin_operatii
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
