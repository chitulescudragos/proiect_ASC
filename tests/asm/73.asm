.data
n: .long 0b10110100
format: .asciz "%u\n"

.text
.globl main
main:
    pushl %ebx
    movl $1, %eax
    cpuid
    movl n, %eax
    testl $(1 << 23), %ecx
    jz fara_popcnt
    popcntl %eax, %edx
    jmp rezultat

fara_popcnt:
    xorl %edx, %edx
    movl $32, %ecx
bit:
    shrl $1, %eax
    adcl $0, %edx
    loop bit

rezultat:
    pushl %edx
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
