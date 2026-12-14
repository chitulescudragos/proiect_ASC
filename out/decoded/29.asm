.section .rodata
citire:
    .asciz "%lld"
da:
    .asciz "PRIM"
nu:
    .asciz "NEPRIM"
.bss
n:
    .space 8
.text
.globl main
main:
    pushl %ebx
    pushl $n
    pushl $citire
    call scanf
    addl $8, %esp
    cmpl $1, %eax
    jne invalid
    cmpl $0, n + 4
    jne invalid
    movl n, %ecx
    cmpl $2, %ecx
    jb neprim
    je prim
    subl $2, %ecx
    cmpl $65534, %ecx
    jbe incearca
    movl $65534, %ecx
incearca:
    leal 1(%ecx), %ebx
    movl n, %eax
    xorl %edx, %edx
    divl %ebx
    testl %edx, %edx
    jz neprim
    loop incearca
prim:
    movl $da, %eax
    jmp afiseaza
neprim:
    movl $nu, %eax
afiseaza:
    subl $4, %esp
    pushl %eax
    call puts
    addl $8, %esp
    xorl %eax, %eax
    popl %ebx
    ret
invalid:
    movl $1, %eax
    popl %ebx
    ret
