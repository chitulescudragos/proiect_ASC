.globl main
.section .rodata
L0:
    .asciz "%lld"
L1:
    .asciz "%u\n"
L2:
    .asciz "Se cere un număr natural pe 32 de biți."
.bss
L3:
    .space 8
.text
main:
    subl $4, %esp
    pushl $L3
    pushl $L0
    call scanf
    addl $12, %esp
    cmpl $1, %eax
    jne L6
    cmpl $0, L3 + 4
    jne L6
    xorl %eax, %eax
    movl $32768, %ecx
L4:
    movl %eax, %edx
    orl %ecx, %edx
    imull %edx, %edx
    cmpl L3, %edx
    ja L5
    orl %ecx, %eax
L5:
    shrl $1, %ecx
    jne L4
    subl $4, %esp
    pushl %eax
    pushl $L1
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
L6:
    subl $8, %esp
    pushl $L2
    call puts
    addl $12, %esp
    movl $1, %eax
    ret
