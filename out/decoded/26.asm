.data
x:
    .long 99
y:
    .long 7
saisprezece:
    .long 16
bine:
    .ascii "PASS\n"
lungime = . - bine
rau:
    .ascii "FAIL\n"
.text
.globl main
main:
    movl x, %eax
    xorl %edx, %edx
    divl saisprezece
    movl %eax, %esi
    movl y, %eax
    mull saisprezece
    addl %eax, %esi
    movl x, %ecx
    movl y, %edx
    shrl $4, %ecx
    shll $4, %edx
    addl %edx, %ecx
compara:
    cmpl %ecx, %esi
    jne diferite
    movl $bine, %ecx
    jmp afiseaza
diferite:
    movl $rau, %ecx
afiseaza:
    movl $4, %eax
    movl $1, %ebx
    movl $lungime, %edx
    int $128
    movl $1, %eax
    xorl %ebx, %ebx
    int $128
