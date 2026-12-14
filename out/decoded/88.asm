.data
numar:
    .float -6.5
format:
    .asciz "S = %u, E = %u, fractie = 0x%06x\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    movl numar, %eax
    movl %eax, %ecx
    movl %eax, %edx
    shrl $31, %eax
    shrl $23, %ecx
    andl $255, %ecx
    andl $8388607, %edx
    pushl %edx
    pushl %ecx
    pushl %eax
    pushl $format
    call printf
    xorl %eax, %eax
    leave
    ret
