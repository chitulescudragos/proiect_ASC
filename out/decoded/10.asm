.data
x:
    .long 30
y:
    .long 7
.bss
sum:
    .space 4
dif:
    .space 4
prod:
    .space 8
cat:
    .space 4
rest:
    .space 4
.section .rodata
format:
    .asciz "suma = %d, diferenta = %d, produsul = %lld, catul = %d, restul = %d\n"
.text
.globl main
main:
    movl x, %eax
    addl y, %eax
    movl %eax, sum
    movl x, %eax
    subl y, %eax
    movl %eax, dif
    movl x, %eax
    imull y
    movl %eax, prod
    movl %edx, prod + 4
    movl x, %eax
    cltd
    idivl y
    movl %eax, cat
    movl %edx, rest
rezultat:
    pushl rest
    pushl cat
    pushl prod + 4
    pushl prod
    pushl dif
    pushl sum
    pushl $format
    call printf
    addl $28, %esp
    xorl %eax, %eax
    ret
