.globl main
.globl aduna
.section .rodata
L0:
    .asciz "s = %ld, s1 = %ld\n"
.bss
L1:
    .space 4
L2:
    .space 4
.text
aduna:
    pushl %ebp
    movl %esp, %ebp
    movl 8(%ebp), %edx
    movl $0, (%edx)
    xorl %ecx, %ecx
L3:
    cmpl 12(%ebp), %ecx
    jge L4
    movl 16(%ebp, %ecx, 4), %eax
    addl %eax, (%edx)
    incl %ecx
    jmp L3
L4:
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $4, %esp
    pushl $3
    pushl $2
    pushl $1
    pushl $3
    pushl $L1
    call aduna
    addl $20, %esp
    subl $4, %esp
    pushl $20
    pushl $10
    pushl $2
    pushl $L2
    call aduna
    addl $16, %esp
    subl $4, %esp
    pushl L2
    pushl L1
    pushl $L0
    call printf
    xorl %eax, %eax
    leave
    ret
