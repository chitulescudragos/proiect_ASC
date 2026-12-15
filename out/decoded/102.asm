.globl aduna
.globl iteratie
.globl main
.section .rodata
L0:
    .asciz "z = %ld\n"
.text
aduna:
    movl 4(%esp), %eax
    addl 8(%esp), %eax
    ret
iteratie:
    pushl %ebp
    movl %esp, %ebp
    movl 8(%ebp), %ecx
    movl 12(%ebp), %edx
    pushl (%edx)
    pushl (%ecx)
    call aduna
    movl 8(%ebp), %ecx
    movl 12(%ebp), %edx
    pushl (%edx)
    popl (%ecx)
    movl %eax, (%edx)
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $20, %esp
    pushl %esi
    movl $5, -4(%ebp)
    movl $1, -8(%ebp)
    movl $1, -12(%ebp)
    movl $2, %esi
L1:
    cmpl -4(%ebp), %esi
    jge L2
    leal -12(%ebp), %edx
    leal -8(%ebp), %ecx
    pushl %edx
    pushl %ecx
    call iteratie
    addl $8, %esp
    incl %esi
    jmp L1
L2:
    movl -12(%ebp), %eax
    movl %eax, -16(%ebp)
    pushl -16(%ebp)
    pushl $L0
    call printf
    addl $8, %esp
    popl %esi
    xorl %eax, %eax
    leave
    ret
